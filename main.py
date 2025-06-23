import discord
from discord.ext import commands, tasks
import asyncio
import os
import random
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
    print("Dev by CodeX team 💻")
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

# PREFIX COMMANDS
@bot.command(name="جيش")
async def army_prefix(ctx, *, army_name):
    """Create army with prefix command"""
    try:
        user_id = ctx.author.id
        
        # Check if user already has an army
        existing_army = await db.get_player(user_id)
        if existing_army:
            embed = embed_manager.error_embed("لديك جيش بالفعل!", f"جيشك: {existing_army['army_name']}")
            await ctx.send(embed=embed)
            return
        
        # Create new army
        success = await db.create_player(user_id, ctx.author.name, army_name)
        if success:
            embed = embed_manager.success_embed(
                "تم إنشاء الجيش بنجاح! 🎖️",
                f"**اسم الجيش:** {army_name}\n**الجنود:** 100\n**العملات:** 0\n\n*Dev by CodeX team* 💻"
            )
            await ctx.send(embed=embed)
        else:
            embed = embed_manager.error_embed("فشل في إنشاء الجيش", "حاول مرة أخرى")
            await ctx.send(embed=embed)
    except Exception as e:
        print(f"Error in army_prefix: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ غير متوقع")
        await ctx.send(embed=embed)

@bot.command(name="غارة")
async def raid_prefix(ctx, raids: int = 1):
    """Raid command with prefix"""
    try:
        user_id = ctx.author.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        if player['soldiers'] <= 0:
            embed = embed_manager.error_embed("لا يوجد لديك جنود!", "جيشك محطم، ابدأ من جديد")
            await ctx.send(embed=embed)
            return
        
        if raids < 1 or raids > 10:
            embed = embed_manager.error_embed("عدد غير صحيح", "يمكنك القيام بـ 1-10 غارات في المرة الواحدة")
            await ctx.send(embed=embed)
            return
        
        # Check cooldown
        cooldown_remaining = await game_logic.check_raid_cooldown(user_id)
        if cooldown_remaining > 0:
            embed = embed_manager.error_embed(
                "انتظر قليلاً! ⏰", 
                f"يمكنك القيام بغارة أخرى خلال {cooldown_remaining} ثانية"
            )
            await ctx.send(embed=embed)
            return
        
        # Execute raids
        total_coins_earned = 0
        total_soldiers_lost = 0
        raid_results = []
        
        for i in range(raids):
            if player['soldiers'] <= 0:
                break
                
            result = await game_logic.execute_raid(user_id)
            if result:
                total_coins_earned += result['coins_earned']
                total_soldiers_lost += result['soldiers_lost']
                raid_results.append(result)
                player['soldiers'] -= result['soldiers_lost']
        
        if raid_results:
            await game_logic.set_raid_cooldown(user_id)
            embed = embed_manager.raid_result_embed(
                raid_results, total_coins_earned, total_soldiers_lost, player['soldiers']
            )
            embed.set_footer(text="Dev by CodeX team 💻")
            await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in raid_prefix: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ أثناء الغارة")
        await ctx.send(embed=embed)

@bot.command(name="متجر")
async def shop_prefix(ctx):
    """Shop command with prefix"""
    try:
        user_id = ctx.author.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        embed, view = await shop_manager.create_shop_menu(player)
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed, view=view)
        
    except Exception as e:
        print(f"Error in shop_prefix: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في المتجر")
        await ctx.send(embed=embed)

@bot.command(name="حالة")
async def status_prefix(ctx):
    """Status command with prefix"""
    try:
        user_id = ctx.author.id
        player = await db.get_player(user_id)
        
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        embed = await embed_manager.player_status_embed(player, ctx.author)
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in status_prefix: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ في عرض الحالة")
        await ctx.send(embed=embed)

@bot.command(name="هجوم")
async def attack_prefix(ctx, target: discord.Member):
    """Attack command with prefix"""
    try:
        attacker_id = ctx.author.id
        target_id = target.id
        
        if attacker_id == target_id:
            embed = embed_manager.error_embed("خطأ", "لا يمكنك مهاجمة نفسك!")
            await ctx.send(embed=embed)
            return
        
        attacker = await db.get_player(attacker_id)
        target_player = await db.get_player(target_id)
        
        if not attacker:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        if not target_player:
            embed = embed_manager.error_embed("الهدف لا يملك جيش", "الهدف لم ينشئ جيشه بعد")
            await ctx.send(embed=embed)
            return
        
        # Check if target has walls
        if target_player.get('walls', 0) > 0:
            embed = embed_manager.error_embed(
                "محمي بالأسوار! 🏰", 
                f"{target.display_name} محمي بـ {target_player['walls']} سور\nيجب تدمير الأسوار أولاً بالصواريخ"
            )
            await ctx.send(embed=embed)
            return
        
        # Check cooldown
        cooldown_remaining = await combat.check_attack_cooldown(attacker_id)
        if cooldown_remaining > 0:
            embed = embed_manager.error_embed(
                "انتظر قليلاً! ⏰", 
                f"يمكنك مهاجمة لاعب آخر خلال {cooldown_remaining} ثانية"
            )
            await ctx.send(embed=embed)
            return
        
        # Execute attack
        result = await combat.execute_attack(attacker_id, target_id)
        
        if result:
            embed = embed_manager.attack_result_embed(ctx.author, target, result)
            embed.set_footer(text="Dev by CodeX team 💻")
            await ctx.send(embed=embed)
            
            # Notify target
            try:
                notify_embed = embed_manager.attack_notification_embed(ctx.author, result)
                notify_embed.set_footer(text="Dev by CodeX team 💻")
                await target.send(embed=notify_embed)
            except:
                pass
        else:
            embed = embed_manager.error_embed("فشل الهجوم", "حاول مرة أخرى")
            await ctx.send(embed=embed)
            
    except Exception as e:
        print(f"Error in attack_prefix: {e}")
        embed = embed_manager.error_embed("خطأ في النظام", "حدث خطأ أثناء الهجوم")
        await ctx.send(embed=embed)

# WAR GAMES
@bot.command(name="مبارزة")
async def duel_game(ctx, choice=None):
    """Military duel game"""
    try:
        if not choice:
            embed = discord.Embed(
                title="⚔️ مبارزة عسكرية",
                description="استخدم: `!مبارزة [سيف/رمح/درع]`\n\n🗡️ **السيف** يهزم الرمح\n🛡️ **الدرع** يصد السيف\n🏹 **الرمح** يخترق الدرع",
                color=0xff4500
            )
            embed.set_footer(text="Dev by CodeX team 💻")
            await ctx.send(embed=embed)
            return
        
        choices = ['سيف', 'رمح', 'درع']
        user_choice = choice.lower()
        bot_choice = random.choice(choices)
        
        # Normalize input
        if user_choice in ['سيف', 'sword']:
            user_choice = 'سيف'
            user_emoji = "🗡️"
        elif user_choice in ['رمح', 'spear']:
            user_choice = 'رمح'
            user_emoji = "🏹"
        elif user_choice in ['درع', 'shield']:
            user_choice = 'درع'
            user_emoji = "🛡️"
        else:
            embed = discord.Embed(
                title="❌ سلاح غير صحيح",
                description="استخدم: سيف، رمح، أو درع",
                color=0xff0000
            )
            await ctx.send(embed=embed)
            return
        
        bot_emojis = {'سيف': '🗡️', 'رمح': '🏹', 'درع': '🛡️'}
        bot_emoji = bot_emojis[bot_choice]
        
        # Determine winner
        if user_choice == bot_choice:
            result = "تعادل في المبارزة! ⚔️"
            color = 0xffa500
            coins = 5
        elif (user_choice == 'سيف' and bot_choice == 'رمح') or \
             (user_choice == 'درع' and bot_choice == 'سيف') or \
             (user_choice == 'رمح' and bot_choice == 'درع'):
            result = "انتصرت في المبارزة! 🏆"
            color = 0x00ff00
            coins = 15
        else:
            result = "هُزمت في المبارزة! 💀"
            color = 0xff0000
            coins = 0
        
        # Give coins if player has army
        player = await db.get_player(ctx.author.id)
        if player and coins > 0:
            await db.add_coins(ctx.author.id, coins)
            result += f" (+{coins} عملة)"
        
        embed = discord.Embed(
            title="⚔️ مبارزة عسكرية",
            description=f"**أنت:** {user_emoji} {user_choice}\n**العدو:** {bot_emoji} {bot_choice}\n\n{result}",
            color=color
        )
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in duel_game: {e}")

@bot.command(name="استطلاع")
async def recon_mission(ctx):
    """Military reconnaissance mission"""
    try:
        # Random reconnaissance outcomes
        recon_results = [
            {"name": "دورية استطلاع", "soldiers": random.randint(5, 15), "coins": random.randint(20, 40)},
            {"name": "مراقبة العدو", "soldiers": random.randint(10, 25), "coins": random.randint(30, 60)},
            {"name": "استطلاع المنطقة", "soldiers": random.randint(3, 12), "coins": random.randint(15, 35)},
            {"name": "مهمة تجسس", "soldiers": random.randint(20, 40), "coins": random.randint(50, 100)}
        ]
        
        mission = random.choice(recon_results)
        success = random.choice([True, False])
        
        player = await db.get_player(ctx.author.id)
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        embed = discord.Embed(
            title=f"🔍 {mission['name']}",
            color=0x8B4513
        )
        
        if success:
            embed.description = f"**نجحت المهمة!** 🎖️\n\nحصلت على معلومات استخباراتية قيمة"
            embed.color = 0x00ff00
            embed.add_field(name="💰 مكافأة المهمة", value=f"+{mission['coins']} عملة", inline=True)
            embed.add_field(name="🪖 جنود مدربون", value=f"+{mission['soldiers']} جندي", inline=True)
            
            await db.add_coins(ctx.author.id, mission['coins'])
            await db.update_player(ctx.author.id, soldiers=player['soldiers'] + mission['soldiers'])
        else:
            losses = random.randint(1, 5)
            embed.description = f"**فشلت المهمة!** 💀\n\nتم اكتشاف دوريتك من قبل العدو"
            embed.color = 0xff0000
            embed.add_field(name="💀 خسائر", value=f"-{losses} جندي", inline=True)
            
            new_soldiers = max(0, player['soldiers'] - losses)
            await db.update_player(ctx.author.id, soldiers=new_soldiers)
        
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in recon_mission: {e}")

@bot.command(name="قنص")
async def sniper_mission(ctx):
    """Sniper training mission"""
    try:
        player = await db.get_player(ctx.author.id)
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        # Sniper accuracy test
        hit_chance = random.random()
        target_distance = random.randint(200, 800)
        
        embed = discord.Embed(
            title="🎯 مهمة قنص",
            description=f"**المسافة للهدف:** {target_distance} متر",
            color=0x556B2F
        )
        
        if hit_chance > 0.4:  # 60% success rate
            headshot = hit_chance > 0.85  # 15% chance for headshot
            if headshot:
                embed.add_field(name="🎯 إصابة في الرأس!", value="قنص دقيق ومميت!", inline=False)
                embed.color = 0xFFD700
                coins = 30
                soldiers = 3
            else:
                embed.add_field(name="✅ إصابة ناجحة", value="أصبت الهدف بنجاح", inline=False)
                embed.color = 0x00FF00
                coins = 15
                soldiers = 1
            
            await db.add_coins(ctx.author.id, coins)
            await db.update_player(ctx.author.id, soldiers=player['soldiers'] + soldiers)
            embed.add_field(name="💰 مكافأة", value=f"+{coins} عملة", inline=True)
            embed.add_field(name="🪖 جنود مدربون", value=f"+{soldiers} قناص", inline=True)
        else:
            embed.add_field(name="❌ أخطأت الهدف", value="تحتاج للمزيد من التدريب", inline=False)
            embed.color = 0xFF0000
            embed.add_field(name="💡 نصيحة", value="كرر التدريب لتحسين دقتك", inline=False)
        
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in sniper_mission: {e}")

@bot.command(name="تفكيك")
async def bomb_defuse(ctx, wire_color=None):
    """Bomb defusing training game"""
    try:
        if wire_color is None:
            embed = discord.Embed(
                title="💣 تفكيك القنبلة",
                description="اختر السلك المناسب لتفكيك القنبلة!\nاستخدم: `!تفكيك [أحمر/أزرق/أخضر/أصفر]`",
                color=0xff6600
            )
            embed.add_field(name="⏰ تحذير!", value="لديك محاولة واحدة فقط!", inline=False)
            embed.set_footer(text="Dev by CodeX team 💻")
            await ctx.send(embed=embed)
            return
        
        player = await db.get_player(ctx.author.id)
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        wire_colors = ['أحمر', 'أزرق', 'أخضر', 'أصفر']
        correct_wire = random.choice(wire_colors)
        user_choice = wire_color.lower()
        
        # Normalize input
        wire_map = {
            'أحمر': 'أحمر', 'احمر': 'أحمر', 'red': 'أحمر',
            'أزرق': 'أزرق', 'ازرق': 'أزرق', 'blue': 'أزرق',
            'أخضر': 'أخضر', 'اخضر': 'أخضر', 'green': 'أخضر',
            'أصفر': 'أصفر', 'اصفر': 'أصفر', 'yellow': 'أصفر'
        }
        
        if user_choice not in wire_map:
            embed = discord.Embed(
                title="❌ لون غير صحيح",
                description="استخدم: أحمر، أزرق، أخضر، أو أصفر",
                color=0xff0000
            )
            await ctx.send(embed=embed)
            return
        
        chosen_wire = wire_map[user_choice]
        
        if chosen_wire == correct_wire:
            embed = discord.Embed(
                title="✅ تم تفكيك القنبلة!",
                description=f"أحسنت! السلك **{correct_wire}** كان الاختيار الصحيح",
                color=0x00ff00
            )
            coins = 50
            soldiers = 5
            await db.add_coins(ctx.author.id, coins)
            await db.update_player(ctx.author.id, soldiers=player['soldiers'] + soldiers)
            embed.add_field(name="💰 مكافأة البطولة", value=f"+{coins} عملة", inline=True)
            embed.add_field(name="🪖 خبراء متفجرات", value=f"+{soldiers} جندي", inline=True)
        else:
            embed = discord.Embed(
                title="💥 انفجرت القنبلة!",
                description=f"اخترت السلك **{chosen_wire}** لكن الصحيح كان **{correct_wire}**",
                color=0xff0000
            )
            losses = random.randint(2, 8)
            new_soldiers = max(0, player['soldiers'] - losses)
            await db.update_player(ctx.author.id, soldiers=new_soldiers)
            embed.add_field(name="💀 ضحايا الانفجار", value=f"-{losses} جندي", inline=False)
        
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in bomb_defuse: {e}")

@bot.command(name="اقتحام")
async def base_assault(ctx):
    """Military base assault mission"""
    try:
        player = await db.get_player(ctx.author.id)
        if not player:
            embed = embed_manager.error_embed("لا يوجد لديك جيش!", "استخدم أمر !جيش لإنشاء جيش")
            await ctx.send(embed=embed)
            return
        
        if player['coins'] < 100:
            embed = embed_manager.error_embed("موارد غير كافية!", "تحتاج 100 عملة لتجهيز مهمة اقتحام")
            await ctx.send(embed=embed)
            return
        
        if player['soldiers'] < 20:
            embed = embed_manager.error_embed("جنود غير كافيين!", "تحتاج على الأقل 20 جندي لمهمة الاقتحام")
            await ctx.send(embed=embed)
            return
        
        # Deduct mission cost
        await db.spend_coins(ctx.author.id, 100)
        
        # Generate mission parameters
        base_types = [
            {"name": "مخبأ العدو", "difficulty": 3, "reward": 300, "soldiers": 15},
            {"name": "نقطة تفتيش", "difficulty": 2, "reward": 200, "soldiers": 10},
            {"name": "مستودع أسلحة", "difficulty": 4, "reward": 500, "soldiers": 25},
            {"name": "معسكر تدريب", "difficulty": 1, "reward": 150, "soldiers": 8}
        ]
        
        target_base = random.choice(base_types)
        success_chance = max(0.3, 1.0 - (target_base['difficulty'] * 0.15))
        mission_success = random.random() < success_chance
        
        embed = discord.Embed(
            title=f"🏴‍☠️ اقتحام {target_base['name']}",
            color=0x8B0000
        )
        
        if mission_success:
            embed.description = f"**نجح الاقتحام!** 🎖️\n\nتم الاستيلاء على الهدف بنجاح"
            embed.color = 0x00ff00
            embed.add_field(name="💰 غنائم الحرب", value=f"+{target_base['reward']} عملة", inline=True)
            embed.add_field(name="🪖 أسرى محررون", value=f"+{target_base['soldiers']} جندي", inline=True)
            embed.add_field(name="⭐ تقييم المهمة", value="ممتاز", inline=True)
            
            await db.add_coins(ctx.author.id, target_base['reward'])
            await db.update_player(ctx.author.id, soldiers=player['soldiers'] + target_base['soldiers'])
        else:
            losses = random.randint(5, 15)
            embed.description = f"**فشل الاقتحام!** 💀\n\nواجهت مقاومة شديدة من العدو"
            embed.color = 0xff0000
            embed.add_field(name="💀 خسائر المعركة", value=f"-{losses} جندي", inline=True)
            embed.add_field(name="📊 حالة المهمة", value="فاشلة", inline=True)
            
            new_soldiers = max(0, player['soldiers'] - losses)
            await db.update_player(ctx.author.id, soldiers=new_soldiers)
            
            if new_soldiers == 0:
                await db.delete_player(ctx.author.id)
                embed.add_field(name="⚠️ تحذير", value="تم تدمير جيشك بالكامل!", inline=False)
        
        embed.add_field(name="🎯 صعوبة المهمة", value=f"{target_base['difficulty']}/5", inline=True)
        embed.set_footer(text="Dev by CodeX team 💻 | تكلفة المهمة: 100 عملة")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in base_assault: {e}")

@bot.command(name="أوامر")
async def commands_list(ctx):
    """List all available commands"""
    try:
        embed = discord.Embed(
            title="📋 قائمة الأوامر العسكرية",
            description="جميع الأوامر والمهام المتاحة في البوت",
            color=0x0099ff
        )
        
        embed.add_field(
            name="⚔️ أوامر الحرب الأساسية",
            value="`!جيش [اسم]` - إنشاء جيش\n`!غارة [عدد]` - غارة على الوحوش\n`!هجوم [@لاعب]` - مهاجمة لاعب\n`!متجر` - فتح المتجر\n`!حالة` - عرض حالة الجيش",
            inline=False
        )
        
        embed.add_field(
            name="🎯 المهام العسكرية",
            value="`!مبارزة [سيف/رمح/درع]` - مبارزة عسكرية\n`!استطلاع` - مهمة استطلاع\n`!قنص` - تدريب القناصة\n`!تفكيك [لون]` - تفكيك القنابل\n`!اقتحام` - اقتحام قواعد العدو",
            inline=False
        )
        
        embed.add_field(
            name="ℹ️ معلومات وأوامر إضافية",
            value="`!أوامر` - قائمة الأوامر\n`/المتصدرين` - قائمة أقوى الجيوش\n`/مساعدة` - المساعدة التفصيلية",
            inline=False
        )
        
        embed.add_field(
            name="💡 نصائح المهام",
            value="• المهام العسكرية تعطي مكافآت أكبر\n• بعض المهام تتطلب موارد للبدء\n• النجاح يعتمد على المهارة والحظ\n• الفشل قد يؤدي لخسارة جنود",
            inline=False
        )
        
        embed.set_footer(text="Dev by CodeX team 💻")
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"Error in commands_list: {e}")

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
