import discord
from discord.ext import commands, tasks
import asyncio
import os
from database import Database
from game_logic import GameLogic
from shop import Shop
from combat import Combat
from embeds import EmbedManager
from config import Config
import traceback

# Bot configuration
intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

# Initialize components
db = Database()
game_logic = GameLogic(db)
shop_manager = Shop(db)
combat = Combat(db)
embed_manager = EmbedManager()
config = Config()

@bot.event
async def on_ready():
    print(f'{bot.user} قد تم تشغيله بنجاح!')
    await db.initialize()
    try:
        synced = await bot.tree.sync()
        print(f"تم مزامنة {len(synced)} أمر")
    except Exception as e:
        print(f"فشل في مزامنة الأوامر: {e}")
    
    # Start maintenance task after bot is ready
    if not maintenance_task.is_running():
        maintenance_task.start()

# Start army command
@bot.tree.command(name="البدء", description="ابدأ لعبتك وأنشئ جيشك")
async def start_army(interaction: discord.Interaction, اسم_الجيش: str):
    try:
        user_id = interaction.user.id
        
        # Check if user already has an army
        existing_army = await db.get_player(user_id)
        if existing_army:
            embed = embed_manager.error_embed("لديك جيش بالفعل!", f"جيشك: {existing_army['army_name']}")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        # Create new army
        success = await db.create_player(user_id, interaction.user.name, اسم_الجيش)
        if success:
            embed = embed_manager.success_embed(
                "تم إنشاء الجيش بنجاح! 🎖️",
                f"**اسم الجيش:** {اسم_الجيش}\n**الجنود:** 100\n**العملات:** 0\n\nيمكنك الآن البدء بالغارات لجمع العملات!"
            )
            await interaction.response.send_message(embed=embed)
        else:
            embed = embed_manager.error_embed("فشل في إنشاء الجيش", "حاول مرة أخرى")
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception as e:
        print(f"Error in start_army: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ غير متوقع")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Raid command
@bot.tree.command(name="غارة", description="قم بغارة على الوحوش لجمع العملات")
async def raid(interaction: discord.Interaction, عدد_الغارات: int = 1):
    try:
        user_id = interaction.user.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر /البدء لإنشاء جيش")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        if player['soldiers'] <= 0:
            embed = embed_manager.error_embed("لا يوجد لديك جنود!", "جيشك محطم، ابدأ من جديد")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        if عدد_الغارات < 1 or عدد_الغارات > 10:
            embed = embed_manager.error_embed("عدد غير صحيح", "يمكنك القيام بـ 1-10 غارات في المرة الواحدة")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        # Check cooldown
        cooldown_remaining = await game_logic.check_raid_cooldown(user_id)
        if cooldown_remaining > 0:
            embed = embed_manager.error_embed(
                "انتظر قليلاً! ⏰", 
                f"يمكنك القيام بغارة أخرى خلال {cooldown_remaining} ثانية"
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        await interaction.response.defer()
        
        total_coins_earned = 0
        total_soldiers_lost = 0
        raid_results = []
        
        for i in range(عدد_الغارات):
            if player['soldiers'] <= 0:
                break
                
            result = await game_logic.execute_raid(user_id)
            if result:
                total_coins_earned += result['coins_earned']
                total_soldiers_lost += result['soldiers_lost']
                raid_results.append(result)
                player['soldiers'] -= result['soldiers_lost']
        
        if not raid_results:
            embed = embed_manager.error_embed("فشلت الغارة", "حاول مرة أخرى")
            await interaction.followup.send(embed=embed)
            return
        
        # Update cooldown
        await game_logic.set_raid_cooldown(user_id)
        
        # Create result embed
        embed = embed_manager.raid_result_embed(
            raid_results, total_coins_earned, total_soldiers_lost, player['soldiers']
        )
        await interaction.followup.send(embed=embed)
        
    except Exception as e:
        print(f"Error in raid: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ أثناء الغارة")
        await interaction.followup.send(embed=embed)

# Shop command
@bot.tree.command(name="شراء", description="تسوق لشراء الجنود والمعدات")
async def shop_command(interaction: discord.Interaction):
    try:
        user_id = interaction.user.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر /البدء لإنشاء جيش")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        embed, view = await shop_manager.create_shop_menu(player)
        await interaction.response.send_message(embed=embed, view=view)
        
    except Exception as e:
        print(f"Error in shop: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في المتجر")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Attack command
@bot.tree.command(name="هجوم", description="هاجم لاعب آخر")
async def attack(interaction: discord.Interaction, الهدف: discord.Member):
    try:
        attacker_id = interaction.user.id
        target_id = الهدف.id
        
        if attacker_id == target_id:
            embed = embed_manager.error_embed("خطأ", "لا يمكنك مهاجمة نفسك!")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        attacker = await db.get_player(attacker_id)
        target = await db.get_player(target_id)
        
        if not attacker:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر /البدء لإنشاء جيش")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        if not target:
            embed = embed_manager.error_embed("الهدف لا يملك جيش", "الهدف لم ينشئ جيشه بعد")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        # Check if target has walls
        if target.get('walls', 0) > 0:
            embed = embed_manager.error_embed(
                "محمي بالأسوار! 🏰", 
                f"{الهدف.display_name} محمي بـ {target['walls']} سور\nيجب تدمير الأسوار أولاً بالصواريخ"
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        # Check cooldown
        cooldown_remaining = await combat.check_attack_cooldown(attacker_id)
        if cooldown_remaining > 0:
            embed = embed_manager.error_embed(
                "انتظر قليلاً! ⏰", 
                f"يمكنك مهاجمة لاعب آخر خلال {cooldown_remaining} ثانية"
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        await interaction.response.defer()
        
        # Execute attack
        result = await combat.execute_attack(attacker_id, target_id)
        
        if result:
            embed = embed_manager.attack_result_embed(
                interaction.user, الهدف, result
            )
            await interaction.followup.send(embed=embed)
            
            # Notify target
            try:
                target_user = bot.get_user(target_id)
                if target_user:
                    notify_embed = embed_manager.attack_notification_embed(
                        interaction.user, result
                    )
                    await target_user.send(embed=notify_embed)
            except:
                pass  # Ignore if can't send DM
        else:
            embed = embed_manager.error_embed("فشل الهجوم", "حاول مرة أخرى")
            await interaction.followup.send(embed=embed)
            
    except Exception as e:
        print(f"Error in attack: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ أثناء الهجوم")
        await interaction.followup.send(embed=embed)

# Missile attack command
@bot.tree.command(name="قصف", description="قصف لاعب بالصواريخ")
async def missile_attack(interaction: discord.Interaction, الهدف: discord.Member):
    try:
        attacker_id = interaction.user.id
        target_id = الهدف.id
        
        if attacker_id == target_id:
            embed = embed_manager.error_embed("خطأ", "لا يمكنك قصف نفسك!")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        attacker = await db.get_player(attacker_id)
        target = await db.get_player(target_id)
        
        if not attacker:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر /البدء لإنشاء جيش")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        if not target:
            embed = embed_manager.error_embed("الهدف لا يملك جيش", "الهدف لم ينشئ جيشه بعد")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        # Get player missiles
        missiles = await db.get_player_missiles(attacker_id)
        if not missiles or len(missiles) == 0:
            embed = embed_manager.error_embed("لا يوجد صواريخ", "اشتر صواريخ من المتجر أولاً")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        embed, view = await combat.create_missile_menu(attacker, target, missiles, الهدف)
        await interaction.response.send_message(embed=embed, view=view)
        
    except Exception as e:
        print(f"Error in missile_attack: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في القصف")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Status command
@bot.tree.command(name="حالة", description="اعرض حالة جيشك")
async def status(interaction: discord.Interaction):
    try:
        user_id = interaction.user.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر /البدء لإنشاء جيش")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        
        embed = await embed_manager.player_status_embed(player, interaction.user)
        await interaction.response.send_message(embed=embed)
        
    except Exception as e:
        print(f"Error in status: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في عرض الحالة")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Leaderboard command
@bot.tree.command(name="المتصدرين", description="اعرض قائمة أقوى الجيوش")
async def leaderboard(interaction: discord.Interaction):
    try:
        top_players = await db.get_leaderboard()
        embed = await embed_manager.leaderboard_embed(top_players, bot)
        await interaction.response.send_message(embed=embed)
        
    except Exception as e:
        print(f"Error in leaderboard: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في عرض المتصدرين")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Help command
@bot.tree.command(name="مساعدة", description="اعرض قائمة الأوامر والمساعدة")
async def help_command(interaction: discord.Interaction):
    try:
        embed = embed_manager.help_embed()
        await interaction.response.send_message(embed=embed)
        
    except Exception as e:
        print(f"Error in help: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في عرض المساعدة")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Error handler
@bot.event
async def on_application_command_error(interaction: discord.Interaction, error):
    print(f"Command error: {error}")
    print(traceback.format_exc())
    
    if not interaction.response.is_done():
        embed = embed_manager.error_embed("خطأ في الأمر", "حدث خطأ أثناء تنفيذ الأمر")
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Background task for cleanup and maintenance
@tasks.loop(hours=1)
async def maintenance_task():
    try:
        await db.cleanup_expired_cooldowns()
        print("تم تنظيف البيانات المنتهية الصلاحية")
    except Exception as e:
        print(f"Error in maintenance: {e}")

@maintenance_task.before_loop
async def before_maintenance():
    await bot.wait_until_ready()

# Start the bot
if __name__ == "__main__":
    TOKEN = os.getenv("DISCORD_TOKEN", "YOUR_DISCORD_BOT_TOKEN")
    bot.run(TOKEN)
