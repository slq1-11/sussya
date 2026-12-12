import os
import json
import time
import random
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands
from aiohttp import web
from dotenv import load_dotenv

# ========= الإعدادات =========
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
WELCOME_CHANNEL_ID = int(os.getenv("WELCOME_CHANNEL_ID", "0"))
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0"))
AUTO_ROLE_ID = int(os.getenv("AUTO_ROLE_ID", "0"))
API_PORT = int(os.getenv("API_PORT", "8080"))
ALLOWED_ORIGIN = os.getenv("ALLOWED_ORIGIN", "*")  # رابط موقعك، أو * للسماح للكل

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ========= نظام اللفلات (تخزين في ملف JSON) =========
LEVELS_FILE = "levels.json"
XP_COOLDOWN = 60  # ثانية بين كل XP وXP لنفس العضو


def load_levels():
    try:
        with open(LEVELS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_levels():
    with open(LEVELS_FILE, "w", encoding="utf-8") as f:
        json.dump(levels, f, ensure_ascii=False, indent=2)


def xp_needed(level: int) -> int:
    return 5 * level ** 2 + 50 * level + 100


def get_user(guild_id: int, user_id: int) -> dict:
    g = levels.setdefault(str(guild_id), {})
    return g.setdefault(str(user_id), {"xp": 0, "level": 0})


levels = load_levels()
cooldowns = {}


# ========= أداة السجلات =========
async def send_log(guild: discord.Guild, embed: discord.Embed):
    channel = guild.get_channel(LOG_CHANNEL_ID)
    if channel:
        await channel.send(embed=embed)


# ========= واجهة API للموقع =========
async def stats_handler(request: web.Request):
    data = {
        "servers": len(bot.guilds),
        "members": sum(g.member_count or 0 for g in bot.guilds),
        "commands": len(bot.tree.get_commands()),
    }
    return web.json_response(data, headers={"Access-Control-Allow-Origin": ALLOWED_ORIGIN})


async def setup_hook():
    app = web.Application()
    app.router.add_get("/api/stats", stats_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", API_PORT).start()
    print(f"🌐 API شغالة على المنفذ {API_PORT}")


bot.setup_hook = setup_hook


# ========= الأحداث =========
@bot.event
async def on_ready():
    synced = await bot.tree.sync()
    print(f"✅ {bot.user} شغّال | {len(synced)} أمر سلاش")


@bot.event
async def on_member_join(member: discord.Member):
    # رتبة تلقائية
    role = member.guild.get_role(AUTO_ROLE_ID)
    if role:
        try:
            await member.add_roles(role, reason="رتبة تلقائية")
        except discord.Forbidden:
            print("⚠️ البوت ما يقدر يعطي الرتبة، ارفع رتبته فوقها.")

    # رسالة ترحيب
    channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
    if channel:
        embed = discord.Embed(
            title="أهلًا وسهلًا! 🎉",
            description=f"نورت السيرفر {member.mention}\nأنت العضو رقم **{member.guild.member_count}**",
            color=discord.Color.green(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await channel.send(embed=embed)

    await send_log(member.guild, discord.Embed(
        description=f"📥 دخل {member.mention} ({member})", color=discord.Color.green()))


@bot.event
async def on_member_remove(member: discord.Member):
    await send_log(member.guild, discord.Embed(
        description=f"📤 طلع {member} ", color=discord.Color.orange()))


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return

    # إعطاء XP مع كولداون
    key = (message.guild.id, message.author.id)
    now = time.time()
    if now - cooldowns.get(key, 0) >= XP_COOLDOWN:
        cooldowns[key] = now
        data = get_user(message.guild.id, message.author.id)
        data["xp"] += random.randint(15, 25)
        if data["xp"] >= xp_needed(data["level"]):
            data["xp"] -= xp_needed(data["level"])
            data["level"] += 1
            await message.channel.send(
                f"🎉 مبروك {message.author.mention}! وصلت لفل **{data['level']}**")
        save_levels()

    await bot.process_commands(message)


@bot.event
async def on_message_delete(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    embed = discord.Embed(title="🗑️ رسالة محذوفة", color=discord.Color.red())
    embed.add_field(name="الكاتب", value=message.author.mention)
    embed.add_field(name="الروم", value=message.channel.mention)
    embed.add_field(name="المحتوى", value=message.content[:1000] or "(بدون نص)", inline=False)
    await send_log(message.guild, embed)


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.author.bot or not before.guild or before.content == after.content:
        return
    embed = discord.Embed(title="✏️ رسالة معدّلة", color=discord.Color.blue())
    embed.add_field(name="الكاتب", value=before.author.mention)
    embed.add_field(name="الروم", value=before.channel.mention)
    embed.add_field(name="قبل", value=before.content[:1000] or "-", inline=False)
    embed.add_field(name="بعد", value=after.content[:1000] or "-", inline=False)
    await send_log(before.guild, embed)


# ========= أوامر الإشراف =========
@bot.tree.command(name="kick", description="طرد عضو")
@app_commands.describe(member="العضو", reason="السبب")
@app_commands.default_permissions(kick_members=True)
@app_commands.checks.has_permissions(kick_members=True)
async def kick(interaction: discord.Interaction, member: discord.Member, reason: str = "بدون سبب"):
    await member.kick(reason=reason)
    await interaction.response.send_message(f"👢 تم طرد {member.mention} | السبب: {reason}")


@bot.tree.command(name="ban", description="حظر عضو")
@app_commands.describe(member="العضو", reason="السبب")
@app_commands.default_permissions(ban_members=True)
@app_commands.checks.has_permissions(ban_members=True)
async def ban(interaction: discord.Interaction, member: discord.Member, reason: str = "بدون سبب"):
    await member.ban(reason=reason)
    await interaction.response.send_message(f"🔨 تم حظر {member.mention} | السبب: {reason}")


@bot.tree.command(name="timeout", description="إسكات عضو لمدة معينة")
@app_commands.describe(member="العضو", minutes="المدة بالدقائق", reason="السبب")
@app_commands.default_permissions(moderate_members=True)
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout(interaction: discord.Interaction, member: discord.Member,
                  minutes: app_commands.Range[int, 1, 40320], reason: str = "بدون سبب"):
    await member.timeout(timedelta(minutes=minutes), reason=reason)
    await interaction.response.send_message(f"🔇 تم إسكات {member.mention} لمدة {minutes} دقيقة")


@bot.tree.command(name="clear", description="حذف عدد من الرسائل")
@app_commands.describe(amount="عدد الرسائل (1-100)")
@app_commands.default_permissions(manage_messages=True)
@app_commands.checks.has_permissions(manage_messages=True)
async def clear(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"🧹 تم حذف {len(deleted)} رسالة", ephemeral=True)


# ========= أوامر اللفلات =========
@bot.tree.command(name="rank", description="عرض لفلك أو لفل عضو")
async def rank(interaction: discord.Interaction, member: discord.Member = None):
    member = member or interaction.user
    data = get_user(interaction.guild.id, member.id)
    embed = discord.Embed(title=f"📊 {member.display_name}", color=discord.Color.purple())
    embed.add_field(name="اللفل", value=data["level"])
    embed.add_field(name="XP", value=f"{data['xp']} / {xp_needed(data['level'])}")
    embed.set_thumbnail(url=member.display_avatar.url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="top", description="قائمة أعلى 10 أعضاء")
async def top(interaction: discord.Interaction):
    guild_data = levels.get(str(interaction.guild.id), {})
    ranked = sorted(guild_data.items(), key=lambda x: (x[1]["level"], x[1]["xp"]), reverse=True)[:10]
    if not ranked:
        return await interaction.response.send_message("ما فيه بيانات للحين.")
    lines = [f"**{i}.** <@{uid}> — لفل {d['level']}" for i, (uid, d) in enumerate(ranked, 1)]
    embed = discord.Embed(title="🏆 المتصدرين", description="\n".join(lines), color=discord.Color.gold())
    await interaction.response.send_message(embed=embed)


# ========= نظام العملة (Credits) =========
ECONOMY_FILE = "economy.json"
DAILY_COOLDOWN = 24 * 60 * 60   # 24 ساعة
DAILY_MIN, DAILY_MAX = 500, 2000
TRANSFER_TAX = 0.05             # ضريبة التحويل 5%


def load_economy():
    try:
        with open(ECONOMY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_economy():
    with open(ECONOMY_FILE, "w", encoding="utf-8") as f:
        json.dump(economy, f, ensure_ascii=False, indent=2)


def get_wallet(user_id: int) -> dict:
    # العملة عامة لكل السيرفرات مثل ProBot
    return economy.setdefault(str(user_id), {"credits": 0, "last_daily": 0})


economy = load_economy()


@bot.tree.command(name="credits", description="عرض رصيدك أو رصيد عضو")
async def credits(interaction: discord.Interaction, member: discord.User = None):
    member = member or interaction.user
    wallet = get_wallet(member.id)
    await interaction.response.send_message(
        f"💳 رصيد {member.mention}: **{wallet['credits']:,}** كريدت")


@bot.tree.command(name="daily", description="استلام المكافأة اليومية")
async def daily(interaction: discord.Interaction):
    wallet = get_wallet(interaction.user.id)
    remaining = DAILY_COOLDOWN - (time.time() - wallet["last_daily"])
    if remaining > 0:
        h, m = int(remaining // 3600), int(remaining % 3600 // 60)
        return await interaction.response.send_message(
            f"⏳ تقدر تستلم مكافأتك بعد **{h} ساعة و{m} دقيقة**", ephemeral=True)
    amount = random.randint(DAILY_MIN, DAILY_MAX)
    wallet["credits"] += amount
    wallet["last_daily"] = time.time()
    save_economy()
    await interaction.response.send_message(
        f"🎁 استلمت **{amount:,}** كريدت! رصيدك الحين **{wallet['credits']:,}**")


@bot.tree.command(name="transfer", description="تحويل كريدت لعضو")
@app_commands.describe(member="المستلم", amount="المبلغ")
async def transfer(interaction: discord.Interaction, member: discord.User,
                   amount: app_commands.Range[int, 1]):
    if member.bot or member.id == interaction.user.id:
        return await interaction.response.send_message("❌ ما تقدر تحوّل لهذا الحساب.", ephemeral=True)
    sender = get_wallet(interaction.user.id)
    if sender["credits"] < amount:
        return await interaction.response.send_message(
            f"❌ رصيدك ما يكفي. رصيدك: **{sender['credits']:,}**", ephemeral=True)
    tax = int(amount * TRANSFER_TAX)
    received = amount - tax
    sender["credits"] -= amount
    get_wallet(member.id)["credits"] += received
    save_economy()
    await interaction.response.send_message(
        f"💸 {interaction.user.mention} حوّل **{received:,}** كريدت لـ {member.mention}"
        f"\n(الضريبة: {tax:,})")


@bot.tree.command(name="richest", description="أغنى 10 أعضاء")
async def richest(interaction: discord.Interaction):
    ranked = sorted(economy.items(), key=lambda x: x[1]["credits"], reverse=True)[:10]
    ranked = [r for r in ranked if r[1]["credits"] > 0]
    if not ranked:
        return await interaction.response.send_message("ما فيه أحد عنده كريدت للحين.")
    lines = [f"**{i}.** <@{uid}> — {d['credits']:,}" for i, (uid, d) in enumerate(ranked, 1)]
    embed = discord.Embed(title="💰 الأغنى", description="\n".join(lines), color=discord.Color.gold())
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="addcredits", description="إضافة أو خصم كريدت (للإدارة)")
@app_commands.describe(member="العضو", amount="المبلغ (سالب للخصم)")
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def addcredits(interaction: discord.Interaction, member: discord.User, amount: int):
    wallet = get_wallet(member.id)
    wallet["credits"] = max(0, wallet["credits"] + amount)
    save_economy()
    await interaction.response.send_message(
        f"✅ رصيد {member.mention} الحين **{wallet['credits']:,}**", ephemeral=True)


# ========= معالجة الأخطاء =========
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingPermissions):
        msg = "❌ ما عندك صلاحية لهذا الأمر."
    else:
        msg = "❌ صار خطأ. تأكد إن رتبة البوت أعلى من رتبة العضو وعنده الصلاحيات."
        print(error)
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


bot.run(TOKEN)
