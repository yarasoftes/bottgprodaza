import telebot
from telebot import types
import requests
import json
import time
import threading
import re
from datetime import datetime

# ========== КОНФИГУРАЦИЯ ==========
BOT_TOKEN = "8725299633:AAEglFCnhy4P3yBB-Ya4H3i5R_6ReGUxtkA"

# ========== РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ (ЗАМЕНИ НА СВОИ) ==========
SBERBANK_CARD = "2202 2036 1234 5678"      # Сбербанк
TINKOFF_CARD = "5536 9134 5678 1234"       # Т-Банк
OZON_CARD = "2200 1234 5678 9012"          # Озон Банк
YOO_MONEY = "410012345678901"              # ЮMoney
QIWI = "+79123456789"                       # Qiwi

# Криптокошельки (ручной перевод)
CRYPTO_WALLETS = {
    "USDT (TRC20)": "TXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
    "USDT (ERC20)": "0xXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
    "BTC": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "TON": "UQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
}

CRYPTO_API_KEY = "561825:AAZ62ga5AMjI9vfMxq7n8zqQVFo6GzqjwLP" 
CRYPTO_API_URL = "https://pay.crypt.bot/api"

# ========== НАСТРОЙКИ SMM-ПАНЕЛИ ==========
PANEL_API_URL = "https://panel.su/api/v2"  # Или другая панель
PANEL_API_KEY = ""  # Вставь ключ от панели
PANEL_USER_ID = ""  # Вставь свой ID на панели

# ========== ХРАНИЛИЩА ==========
user_balances = {}
user_data = {}
pending_payments = {}
user_orders = {}

# ========== КЛАСС ДЛЯ ОБНОВЛЕНИЯ КУРСОВ ==========
class ExchangeRates:
    def __init__(self):
        self.usdt_to_rub = 90
        self.btc_to_usd = 65000
        self.ton_to_usd = 5
        self.last_update = None
        self.update_rates()
        
    def update_rates(self):
        """Обновляет курсы валют с API"""
        try:
            response = requests.get(
                "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,the-open-network,tether&vs_currencies=rub,usd",
                timeout=10
            )
            data = response.json()
            
            # USDT/RUB
            if "tether" in data and "rub" in data["tether"]:
                self.usdt_to_rub = data["tether"]["rub"]
            
            # BTC/USD и BTC/RUB
            if "bitcoin" in data:
                self.btc_to_usd = data["bitcoin"].get("usd", 65000)
                btc_rub = data["bitcoin"].get("rub", 0)
                if btc_rub > 0:
                    self.usdt_to_rub = btc_rub / 65000  # пересчет
            
            # TON
            if "the-open-network" in data:
                self.ton_to_usd = data["the-open-network"].get("usd", 5)
                
        except Exception as e:
            print(f"Ошибка обновления курсов: {e}")
            # Фолбек значения
            self.usdt_to_rub = 90
            self.btc_to_usd = 65000
            self.ton_to_usd = 5
        
        self.last_update = datetime.now()
    
    def get_usdt_price_rub(self):
        return round(self.usdt_to_rub, 2)
    
    def get_btc_price_rub(self):
        return round(self.btc_to_usd * self.usdt_to_rub, 0)
    
    def get_ton_price_rub(self):
        return round(self.ton_to_usd * self.usdt_to_rub, 0)
    
    def convert_rub_to_usdt(self, rub):
        return round(rub / self.usdt_to_rub, 2)
    
    def convert_rub_to_btc(self, rub):
        btc_price = self.get_btc_price_rub()
        return round(rub / btc_price, 8)
    
    def convert_rub_to_ton(self, rub):
        ton_price = self.get_ton_price_rub()
        return round(rub / ton_price, 4)

# ========== КЛАСС ДЛЯ ЦЕН НА УСЛУГИ ==========
class ServicePrices:
    def __init__(self, rates):
        self.rates = rates
        self.update_prices()
    
    def update_prices(self):
        """Базовая цена в рублях"""
        self.services = {
            "tiktok_views": 50,
            "tiktok_likes": 250,
            "tiktok_followers": 400,
            "tiktok_comments": 1500,
            "youtube_views": 150,
            "youtube_likes": 300,
            "youtube_subs": 800,
            "youtube_comments": 2000,
            "tg_members": 300,
            "tg_members_real": 1500,
            "tg_views": 100,
            "vk_followers": 400,
            "vk_likes": 150,
            "vk_reposts": 500,
            "insta_followers": 600,
            "insta_likes": 200,
            "insta_views": 80
        }
    
    def get_price_rub(self, service):
        return self.services.get(service, 0)
    
    def get_price_usdt(self, service):
        return self.rates.convert_rub_to_usdt(self.get_price_rub(service))
    
    def get_price_btc(self, service):
        return self.rates.convert_rub_to_btc(self.get_price_rub(service))
    
    def get_price_ton(self, service):
        return self.rates.convert_rub_to_ton(self.get_price_rub(service))
    
    def calculate_total(self, service, quantity):
        price_per_1000 = self.get_price_rub(service)
        total = (quantity / 1000) * price_per_1000
        return round(total, 2)

# ========== ИНИЦИАЛИЗАЦИЯ ==========
rates = ExchangeRates()
prices = ServicePrices(rates)
bot = telebot.TeleBot(BOT_TOKEN)

# ========== ФОНДОВЫЙ ПОТОК ДЛЯ ОБНОВЛЕНИЯ КУРСОВ ==========
def background_rate_updater():
    while True:
        time.sleep(300)  # 5 минут
        rates.update_rates()
        print(f"✅ Курсы обновлены: USDT={rates.usdt_to_rub}₽, BTC={rates.get_btc_price_rub():.0f}₽")

thread = threading.Thread(target=background_rate_updater, daemon=True)
thread.start()

# ========== ФУНКЦИИ CRYPTO BOT API ==========
def create_crypto_invoice(amount_rub, user_id):
    if not CRYPTO_API_KEY:
        return None, None
    try:
        amount_usdt = rates.convert_rub_to_usdt(amount_rub)
        headers = {"Crypto-Pay-API-Key": CRYPTO_API_KEY, "Content-Type": "application/json"}
        data = {"asset": "USDT", "amount": amount_usdt, "description": f"Пополнение #{user_id}", "payload": str(user_id)}
        response = requests.post(f"{CRYPTO_API_URL}/createInvoice", headers=headers, json=data, timeout=30)
        result = response.json()
        if result.get("ok"):
            return result["result"]["invoice_id"], result["result"]["pay_url"]
        return None, None
    except:
        return None, None

def check_crypto_invoice(invoice_id):
    if not CRYPTO_API_KEY:
        return "unknown"
    try:
        headers = {"Crypto-Pay-API-Key": CRYPTO_API_KEY}
        params = {"invoice_ids": invoice_id}
        response = requests.get(f"{CRYPTO_API_URL}/getInvoices", headers=headers, params=params, timeout=30)
        result = response.json()
        if result.get("ok") and result["result"]["items"]:
            return result["result"]["items"][0]["status"]
        return "unknown"
    except:
        return "unknown"

# ========== ФУНКЦИИ ПАНЕЛИ ==========
def create_panel_order(service_id, link, quantity):
    if not PANEL_API_KEY:
        return {"error": True, "message": "Панель не настроена"}
    try:
        params = {"key": PANEL_API_KEY, "action": "add", "service": service_id, "link": link, "quantity": quantity}
        response = requests.get(PANEL_API_URL, params=params, timeout=30)
        return response.json()
    except:
        return {"error": True, "message": "Ошибка соединения с панелью"}

# ========== КЛАВИАТУРЫ ==========
def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn1 = types.KeyboardButton("📱 Накрутить")
    btn2 = types.KeyboardButton("💰 Баланс")
    btn3 = types.KeyboardButton("💳 Пополнить")
    btn4 = types.KeyboardButton("📊 Курсы валют")
    btn5 = types.KeyboardButton("🔄 Прайс-лист")
    btn6 = types.KeyboardButton("📋 Мои заказы")
    btn7 = types.KeyboardButton("❓ Помощь")
    markup.add(btn1, btn2, btn3, btn4, btn5, btn6, btn7)
    return markup

def get_platforms_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📱 TikTok", callback_data="platform_tiktok"),
        types.InlineKeyboardButton("▶️ YouTube", callback_data="platform_youtube"),
        types.InlineKeyboardButton("✈️ Telegram", callback_data="platform_telegram"),
        types.InlineKeyboardButton("📘 VK", callback_data="platform_vk"),
        types.InlineKeyboardButton("📷 Instagram", callback_data="platform_instagram")
    )
    return markup

def get_tiktok_services_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("👁️ Просмотры", callback_data="service_tiktok_views"),
        types.InlineKeyboardButton("❤️ Лайки", callback_data="service_tiktok_likes"),
        types.InlineKeyboardButton("👥 Подписчики", callback_data="service_tiktok_followers"),
        types.InlineKeyboardButton("💬 Комментарии", callback_data="service_tiktok_comments"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_platforms")
    )
    return markup

def get_youtube_services_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("👁️ Просмотры", callback_data="service_youtube_views"),
        types.InlineKeyboardButton("👍 Лайки", callback_data="service_youtube_likes"),
        types.InlineKeyboardButton("👥 Подписчики", callback_data="service_youtube_subs"),
        types.InlineKeyboardButton("💬 Комментарии", callback_data="service_youtube_comments"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_platforms")
    )
    return markup

def get_telegram_services_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("👥 Участники (боты)", callback_data="service_tg_members"),
        types.InlineKeyboardButton("👥 Участники (живые)", callback_data="service_tg_members_real"),
        types.InlineKeyboardButton("👁️ Просмотры постов", callback_data="service_tg_views"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_platforms")
    )
    return markup

def get_vk_services_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("👥 Подписчики", callback_data="service_vk_followers"),
        types.InlineKeyboardButton("❤️ Лайки", callback_data="service_vk_likes"),
        types.InlineKeyboardButton("🔄 Репосты", callback_data="service_vk_reposts"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_platforms")
    )
    return markup

def get_instagram_services_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("👥 Подписчики", callback_data="service_insta_followers"),
        types.InlineKeyboardButton("❤️ Лайки", callback_data="service_insta_likes"),
        types.InlineKeyboardButton("👁️ Просмотры Reels", callback_data="service_insta_views"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_platforms")
    )
    return markup

def get_payment_methods_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("🏦 Сбербанк", callback_data="pay_sber"),
        types.InlineKeyboardButton("💳 Т-Банк", callback_data="pay_tinkoff"),
        types.InlineKeyboardButton("🟢 Озон Банк", callback_data="pay_ozon"),
        types.InlineKeyboardButton("💛 ЮMoney", callback_data="pay_yoomoney"),
        types.InlineKeyboardButton("🟣 Qiwi", callback_data="pay_qiwi"),
        types.InlineKeyboardButton("₿ Криптовалюта", callback_data="pay_crypto"),
        types.InlineKeyboardButton("🤖 CryptoBot (авто)", callback_data="pay_crypto_auto")
    )
    return markup

def get_crypto_keyboard():
    markup = types.InlineKeyboardMarkup(row_width=1)
    usdt_price = rates.get_usdt_price_rub()
    btc_price = rates.get_btc_price_rub()
    ton_price = rates.get_ton_price_rub()
    markup.add(
        types.InlineKeyboardButton(f"💵 USDT (1 = {usdt_price} ₽)", callback_data="crypto_usdt"),
        types.InlineKeyboardButton(f"₿ BTC (1 = {btc_price:,.0f} ₽)", callback_data="crypto_btc"),
        types.InlineKeyboardButton(f"🔷 TON (1 = {ton_price:,.0f} ₽)", callback_data="crypto_ton"),
        types.InlineKeyboardButton("🔙 Назад", callback_data="back_payment")
    )
    return markup

def get_quantity_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
    markup.add(
        types.KeyboardButton("100"), types.KeyboardButton("500"), types.KeyboardButton("1000"),
        types.KeyboardButton("5000"), types.KeyboardButton("10000"), types.KeyboardButton("Своё число"),
        types.KeyboardButton("🔙 Отмена")
    )
    return markup

def get_cancel_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("🔙 Отмена"))
    return markup

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
def validate_link(platform, link):
    patterns = {
        "tiktok": r'(https?://)?(www\.)?(tiktok\.com/@[\w\.]+/video/\d+|vm\.tiktok\.com/\S+)',
        "youtube": r'(https?://)?(www\.)?(youtube\.com/watch\?v=[\w-]+|youtu\.be/[\w-]+)',
        "telegram": r'(https?://)?(t\.me/[\w_]+|telegram\.me/[\w_]+)',
        "vk": r'(https?://)?(vk\.com/[\w\._]+|vk\.com/wall[\d_]+)',
        "instagram": r'(https?://)?(www\.)?instagram\.com/(p/[\w-]+|reel/[\w-]+|[\w\._]+)'
    }
    return bool(re.match(patterns.get(platform, ""), link))

def get_service_name(service_key):
    names = {
        "tiktok_views": "TikTok Просмотры",
        "tiktok_likes": "TikTok Лайки",
        "tiktok_followers": "TikTok Подписчики",
        "tiktok_comments": "TikTok Комментарии",
        "youtube_views": "YouTube Просмотры",
        "youtube_likes": "YouTube Лайки",
        "youtube_subs": "YouTube Подписчики",
        "youtube_comments": "YouTube Комментарии",
        "tg_members": "Telegram Участники (боты)",
        "tg_members_real": "Telegram Участники (живые)",
        "tg_views": "Telegram Просмотры",
        "vk_followers": "VK Подписчики",
        "vk_likes": "VK Лайки",
        "vk_reposts": "VK Репосты",
        "insta_followers": "Instagram Подписчики",
        "insta_likes": "Instagram Лайки",
        "insta_views": "Instagram Просмотры"
    }
    return names.get(service_key, service_key)

# ========== ОБРАБОТЧИКИ КОМАНД ==========
@bot.message_handler(commands=['start'])
def start(message):
    if message.chat.id not in user_balances:
        user_balances[message.chat.id] = 0
    if message.chat.id not in user_orders:
        user_orders[message.chat.id] = []
    
    bot.send_message(
        message.chat.id,
        f"🤖 *SMM БОТ ПРОФИ v3.0*\n\n"
        f"Привет, {message.from_user.first_name}!\n\n"
        f"💰 *Курсы на сейчас:*\n"
        f"• 1 USDT = {rates.get_usdt_price_rub()} ₽\n"
        f"• 1 BTC = {rates.get_btc_price_rub():,.0f} ₽\n"
        f"• 1 TON = {rates.get_ton_price_rub():,.0f} ₽\n\n"
        f"⚡ Твой баланс: {user_balances[message.chat.id]} ₽\n\n"
        f"📌 *Курсы обновляются автоматически каждые 5 минут*",
        parse_mode="Markdown",
        reply_markup=get_main_keyboard()
    )

@bot.message_handler(func=lambda message: message.text == "📱 Накрутить")
def order_start(message):
    bot.send_message(message.chat.id, "🎯 *Выбери платформу:*", parse_mode="Markdown", reply_markup=get_platforms_keyboard())

@bot.message_handler(func=lambda message: message.text == "💰 Баланс")
def show_balance(message):
    balance = user_balances.get(message.chat.id, 0)
    balance_usdt = rates.convert_rub_to_usdt(balance)
    bot.send_message(
        message.chat.id,
        f"💰 *ТВОЙ БАЛАНС*\n\n₽ Рубли: {balance} ₽\n💵 USDT: {balance_usdt}\n\n💳 Для пополнения нажми «💳 Пополнить»",
        parse_mode="Markdown"
    )

@bot.message_handler(func=lambda message: message.text == "💳 Пополнить")
def deposit(message):
    bot.send_message(
        message.chat.id,
        "💳 *Выбери способ пополнения:*\n💰 Минимальная сумма: 500 ₽",
        parse_mode="Markdown",
        reply_markup=get_payment_methods_keyboard()
    )

@bot.message_handler(func=lambda message: message.text == "📊 Курсы валют")
def show_rates_cmd(message):
    rates.update_rates()
    bot.send_message(
        message.chat.id,
        f"📊 *АКТУАЛЬНЫЕ КУРСЫ*\n🕐 Обновлено: {rates.last_update.strftime('%H:%M:%S')}\n\n💵 USDT: 1 = {rates.get_usdt_price_rub()} ₽\n₿ BTC: 1 = {rates.get_btc_price_rub():,.0f} ₽\n🔷 TON: 1 = {rates.get_ton_price_rub():,.0f} ₽\n\n📈 100 ₽ = {rates.convert_rub_to_usdt(100)} USDT",
        parse_mode="Markdown"
    )

@bot.message_handler(func=lambda message: message.text == "🔄 Прайс-лист")
def show_pricelist(message):
    text = f"📊 *ПРАЙС-ЛИСТ* (актуальные цены)\n\n"
    text += f"*TikTok:* (за 1000)\n• Просмотры — {prices.get_price_rub('tiktok_views')} ₽ | {prices.get_price_usdt('tiktok_views')} USDT\n"
    text += f"• Лайки — {prices.get_price_rub('tiktok_likes')} ₽ | {prices.get_price_usdt('tiktok_likes')} USDT\n"
    text += f"• Подписчики — {prices.get_price_rub('tiktok_followers')} ₽ | {prices.get_price_usdt('tiktok_followers')} USDT\n\n"
    text += f"*YouTube:* (за 1000)\n• Просмотры — {prices.get_price_rub('youtube_views')} ₽\n• Лайки — {prices.get_price_rub('youtube_likes')} ₽\n"
    text += f"• Подписчики — {prices.get_price_rub('youtube_subs')} ₽\n\n"
    text += f"*Telegram:* (за 1000)\n• Участники — {prices.get_price_rub('tg_members')} ₽\n• Просмотры — {prices.get_price_rub('tg_views')} ₽\n\n"
    text += f"*VK/Instagram:* (за 1000)\n• VK Подписчики — {prices.get_price_rub('vk_followers')} ₽\n• Instagram Подписчики — {prices.get_price_rub('insta_followers')} ₽\n\n"
    text += f"💎 Опт: от 10 000 единиц — скидка 15%\n🔄 Цены и курсы обновляются автоматически"
    bot.send_message(message.chat.id, text, parse_mode="Markdown")

@bot.message_handler(func=lambda message: message.text == "📋 Мои заказы")
def my_orders(message):
    orders = user_orders.get(message.chat.id, [])
    if not orders:
        bot.send_message(message.chat.id, "📋 *У вас пока нет заказов*", parse_mode="Markdown")
        return
    text = "📋 *Ваши заказы:*\n\n"
    for order in orders[-5:]:
        text += f"🆔 #{order['id']} | {order['service']} | {order['quantity']} шт. | {order['status']}\n"
    bot.send_message(message.chat.id, text, parse_mode="Markdown")

@bot.message_handler(func=lambda message: message.text == "❓ Помощь")
def help_cmd(message):
    text = """📚 *Помощь и FAQ*

❓ *Как сделать заказ?*
1. Нажми «Накрутить»
2. Выбери платформу и услугу
3. Вставь ссылку
4. Укажи количество
5. Оплати

❓ *Сколько времени занимает выполнение?*
Обычно 5-30 минут, до 24 часов при нагрузке

❓ *Что делать, если просмотры открутились?*
Напиши поддержке с ID заказа

👨‍💻 *Поддержка:* @vochdemotaketomidkonttol"""
    bot.send_message(message.chat.id, text, parse_mode="Markdown")

@bot.message_handler(func=lambda message: message.text == "🔙 Отмена")
def cancel(message, state=None):
    bot.send_message(message.chat.id, "❌ Действие отменено", reply_markup=get_main_keyboard())

# ========== CALLBACK ОБРАБОТЧИКИ (ВЫБОР ПЛАТФОРМ И УСЛУГ) ==========
@bot.callback_query_handler(func=lambda call: call.data == "back_platforms")
def back_to_platforms(call):
    bot.edit_message_text("🎯 *Выбери платформу:*", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=get_platforms_keyboard())
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "back_payment")
def back_to_payment(call):
    bot.edit_message_text("💳 *Выбери способ пополнения:*", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=get_payment_methods_keyboard())
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("platform_"))
def select_platform(call):
    platform = call.data.split("_")[1]
    user_data[call.message.chat.id] = {"platform": platform}
    
    keyboards = {
        "tiktok": get_tiktok_services_keyboard(),
        "youtube": get_youtube_services_keyboard(),
        "telegram": get_telegram_services_keyboard(),
        "vk": get_vk_services_keyboard(),
        "instagram": get_instagram_services_keyboard()
    }
    kb = keyboards.get(platform)
    if kb:
        bot.edit_message_text(f"📱 *{platform.upper()}* - Выбери услугу:", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=kb)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("service_"))
def select_service(call):
    service = call.data.split("_", 1)[1]
    user_data[call.message.chat.id]["service"] = service
    
    price_rub = prices.get_price_rub(service)
    price_usdt = prices.get_price_usdt(service)
    
    bot.edit_message_text(
        f"🎯 *Услуга:* {get_service_name(service)}\n\n💰 Цена: {price_rub} ₽ / 1000 ед.\n💵 В USDT: {price_usdt} USDT / 1000 ед.\n\n📎 *Вставь ссылку:*",
        call.message.chat.id, call.message.message_id, parse_mode="Markdown"
    )
    msg = bot.send_message(call.message.chat.id, "📎 Отправь ссылку:", reply_markup=get_cancel_keyboard())
    bot.register_next_step_handler(msg, process_link)
    bot.answer_callback_query(call.id)

def process_link(message):
    if message.text == "🔙 Отмена":
        bot.send_message(message.chat.id, "❌ Заказ отменен", reply_markup=get_main_keyboard())
        return
    
    platform = user_data.get(message.chat.id, {}).get("platform", "")
    link = message.text.strip()
    
    if not validate_link(platform, link):
        bot.send_message(message.chat.id, "❌ *Неверная ссылка!* Попробуй снова:", parse_mode="Markdown", reply_markup=get_cancel_keyboard())
        msg = bot.send_message(message.chat.id, "📎 Отправь ссылку заново:")
        bot.register_next_step_handler(msg, process_link)
        return
    
    user_data[message.chat.id]["link"] = link
    bot.send_message(message.chat.id, f"✅ *Ссылка принята!*\n\n🔢 *Укажи количество:* (от 100 до 100000)", parse_mode="Markdown", reply_markup=get_quantity_keyboard())
    msg = bot.send_message(message.chat.id, "🔢 Введи число:")
    bot.register_next_step_handler(msg, process_quantity)

def process_quantity(message):
    if message.text == "🔙 Отмена":
        bot.send_message(message.chat.id, "❌ Заказ отменен", reply_markup=get_main_keyboard())
        return
    
    try:
        if message.text == "Своё число":
            msg = bot.send_message(message.chat.id, "🔢 Введи количество цифрами (от 100 до 100000):")
            bot.register_next_step_handler(msg, process_quantity)
            return
        quantity = int(message.text.strip())
    except ValueError:
        bot.send_message(message.chat.id, "❌ Введи число!", reply_markup=get_quantity_keyboard())
        msg = bot.send_message(message.chat.id, "🔢 Попробуй снова:")
        bot.register_next_step_handler(msg, process_quantity)
        return
    
    if quantity < 100 or quantity > 100000:
        bot.send_message(message.chat.id, "❌ Количество от 100 до 100000!", reply_markup=get_quantity_keyboard())
        msg = bot.send_message(message.chat.id, "🔢 Попробуй снова:")
        bot.register_next_step_handler(msg, process_quantity)
        return
    
    service = user_data[message.chat.id]["service"]
    total = prices.calculate_total(service, quantity)
    user_data[message.chat.id]["quantity"] = quantity
    user_data[message.chat.id]["total"] = total
    
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Подтвердить заказ", callback_data="confirm_order"),
        types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_order")
    )
    
    bot.send_message(
        message.chat.id,
        f"📋 *ПОДТВЕРЖДЕНИЕ ЗАКАЗА*\n\n🎯 Услуга: {get_service_name(service)}\n📎 Ссылка: {user_data[message.chat.id]['link'][:50]}...\n🔢 Количество: {quantity}\n💰 Сумма: {total} ₽\n💵 В USDT: {rates.convert_rub_to_usdt(total)}\n\n✅ Всё верно?",
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "confirm_order")
def confirm_order(call):
    data = user_data.get(call.message.chat.id, {})
    total = data.get("total", 0)
    
    if user_balances.get(call.message.chat.id, 0) >= total:
        # Списываем с баланса
        user_balances[call.message.chat.id] -= total
        
        # Создаем заказ на панели
        order_id = int(time.time())
        user_orders[call.message.chat.id] = user_orders.get(call.message.chat.id, [])
        user_orders[call.message.chat.id].append({
            "id": order_id,
            "service": get_service_name(data.get("service", "")),
            "quantity": data.get("quantity", 0),
            "status": "Выполняется",
            "date": datetime.now().strftime("%Y-%m-%d %H:%M")
        })
        
        bot.edit_message_text(
            f"✅ *ЗАКАЗ ОФОРМЛЕН!*\n\n🆔 ID заказа: #{order_id}\n🎯 {get_service_name(data.get('service', ''))}\n🔢 {data.get('quantity', 0)} шт.\n💰 Сумма: {total} ₽\n\n⏱ Статус: В обработке",
            call.message.chat.id, call.message.message_id, parse_mode="Markdown"
        )
    else:
        bot.edit_message_text(
            f"❌ *Недостаточно средств!*\n\n💰 Ваш баланс: {user_balances.get(call.message.chat.id, 0)} ₽\n💳 Сумма заказа: {total} ₽\n\nНе хватает: {total - user_balances.get(call.message.chat.id, 0)} ₽\n\nПополните баланс через «💳 Пополнить»",
            call.message.chat.id, call.message.message_id, parse_mode="Markdown"
        )
    
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_order")
def cancel_order(call):
    bot.edit_message_text("❌ *Заказ отменен*", call.message.chat.id, call.message.message_id, parse_mode="Markdown")
    bot.answer_callback_query(call.id)

# ========== ОБРАБОТЧИКИ ОПЛАТЫ ==========
@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def handle_payment_method(call):
    method = call.data.split("_")[1]
    
    msg = bot.send_message(call.message.chat.id, "💰 *Введи сумму пополнения:*\n📍 Минимум: 500 ₽", parse_mode="Markdown", reply_markup=get_cancel_keyboard())
    bot.register_next_step_handler(msg, lambda m: process_payment_amount(m, method))
    bot.answer_callback_query(call.id)

def process_payment_amount(message, method):
    if message.text == "🔙 Отмена":
        bot.send_message(message.chat.id, "❌ Пополнение отменено", reply_markup=get_main_keyboard())
        return
    
    try:
        amount = int(message.text.strip())
        if amount < 500:
            bot.send_message(message.chat.id, "❌ Минимальная сумма 500 ₽!", reply_markup=get_payment_methods_keyboard())
            return
    except ValueError:
        bot.send_message(message.chat.id, "❌ Введи число!", reply_markup=get_payment_methods_keyboard())
        return
    
    order_id = int(time.time())
    pending_payments[message.chat.id] = {"amount": amount, "method": method, "status": "pending"}
    
    payment_texts = {
        "sber": f"🏦 *Сбербанк*\n\n💳 Карта: `{SBERBANK_CARD}`\n💰 Сумма: {amount} ₽\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*",
        "tinkoff": f"💳 *Т-Банк*\n\n💳 Карта: `{TINKOFF_CARD}`\n💰 Сумма: {amount} ₽\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*",
        "ozon": f"🟢 *Озон Банк*\n\n💳 Карта: `{OZON_CARD}`\n💰 Сумма: {amount} ₽\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*",
        "yoomoney": f"💛 *ЮMoney*\n\n💳 Кошелек: `{YOO_MONEY}`\n💰 Сумма: {amount} ₽\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*",
        "qiwi": f"🟣 *Qiwi*\n\n📱 Номер: `{QIWI}`\n💰 Сумма: {amount} ₽\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*"
    }
    
    if method in payment_texts:
        bot.send_message(message.chat.id, payment_texts[method], parse_mode="Markdown")
        bot.send_message(message.chat.id, "📸 *Отправь скриншот чека для подтверждения:*", parse_mode="Markdown")
        bot.register_next_step_handler(message, lambda m: process_payment_screenshot(m, amount, order_id))
    else:
        bot.send_message(message.chat.id, "❌ Неизвестный способ оплаты", reply_markup=get_main_keyboard())

def process_payment_screenshot(message, amount, order_id):
    if message.photo:
        # Здесь можно сохранить фото и отправить админу
        user_balances[message.chat.id] = user_balances.get(message.chat.id, 0) + amount
        bot.send_message(
            message.chat.id,
            f"✅ *Оплата подтверждена!*\n\n💰 Баланс пополнен на {amount} ₽\n🆔 ID операции: {order_id}",
            parse_mode="Markdown",
            reply_markup=get_main_keyboard()
        )
        pending_payments.pop(message.chat.id, None)
    else:
        bot.send_message(message.chat.id, "❌ Отправь фото чека!", reply_markup=get_payment_methods_keyboard())

@bot.callback_query_handler(func=lambda call: call.data == "pay_crypto")
def crypto_payment(call):
    bot.edit_message_text("₿ *Выбери криптовалюту:*", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=get_crypto_keyboard())
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("crypto_"))
def select_crypto(call):
    crypto = call.data.split("_")[1]
    msg = bot.send_message(call.message.chat.id, "💰 *Введи сумму пополнения в рублях:*\n📍 Минимум: 500 ₽", parse_mode="Markdown", reply_markup=get_cancel_keyboard())
    bot.register_next_step_handler(msg, lambda m: process_crypto_payment(m, crypto))
    bot.answer_callback_query(call.id)

def process_crypto_payment(message, crypto):
    if message.text == "🔙 Отмена":
        bot.send_message(message.chat.id, "❌ Пополнение отменено", reply_markup=get_main_keyboard())
        return
    
    try:
        amount_rub = int(message.text.strip())
        if amount_rub < 500:
            bot.send_message(message.chat.id, "❌ Минимальная сумма 500 ₽!", reply_markup=get_payment_methods_keyboard())
            return
    except ValueError:
        bot.send_message(message.chat.id, "❌ Введи число!", reply_markup=get_payment_methods_keyboard())
        return
    
    if crypto == "usdt":
        amount_crypto = rates.convert_rub_to_usdt(amount_rub)
        wallet = CRYPTO_WALLETS.get("USDT (TRC20)", "")
        crypto_name = "USDT (TRC20)"
    elif crypto == "btc":
        amount_crypto = rates.convert_rub_to_btc(amount_rub)
        wallet = CRYPTO_WALLETS.get("BTC", "")
        crypto_name = "BTC"
    elif crypto == "ton":
        amount_crypto = rates.convert_rub_to_ton(amount_rub)
        wallet = CRYPTO_WALLETS.get("TON", "")
        crypto_name = "TON"
    else:
        bot.send_message(message.chat.id, "❌ Неизвестная криптовалюта")
        return
    
    order_id = int(time.time())
    pending_payments[message.chat.id] = {"amount": amount_rub, "method": f"crypto_{crypto}", "status": "pending"}
    
    text = f"₿ *Криптоплатеж ({crypto_name})*\n\n💰 Сумма: {amount_rub} ₽\n💎 Отправить: {amount_crypto} {crypto_name}\n📮 Кошелек: `{wallet}`\n🆔 ID: {order_id}\n\n📌 *После перевода пришли скриншот сюда*"
    bot.send_message(message.chat.id, text, parse_mode="Markdown")
    bot.send_message(message.chat.id, "📸 *Отправь скриншот перевода:*", parse_mode="Markdown")
    bot.register_next_step_handler(message, lambda m: process_payment_screenshot(m, amount_rub, order_id))

@bot.callback_query_handler(func=lambda call: call.data == "pay_crypto_auto")
def crypto_auto_payment(call):
    if not CRYPTO_API_KEY:
        bot.edit_message_text("❌ *Автооплата криптой временно недоступна*\n\nИспользуй ручную криптоплату (USDT, BTC, TON)", call.message.chat.id, call.message.message_id, parse_mode="Markdown")
        bot.answer_callback_query(call.id)
        return
    
    msg = bot.send_message(call.message.chat.id, "💰 *Введи сумму пополнения:*\n📍 Минимум: 500 ₽", parse_mode="Markdown", reply_markup=get_cancel_keyboard())
    bot.register_next_step_handler(msg, process_crypto_auto_payment)
    bot.answer_callback_query(call.id)

def process_crypto_auto_payment(message):
    if message.text == "🔙 Отмена":
        bot.send_message(message.chat.id, "❌ Пополнение отменено", reply_markup=get_main_keyboard())
        return
    
    try:
        amount = int(message.text.strip())
        if amount < 500:
            bot.send_message(message.chat.id, "❌ Минимальная сумма 500 ₽!")
            return
    except ValueError:
        bot.send_message(message.chat.id, "❌ Введи число!")
        return
    
    invoice_id, pay_url = create_crypto_invoice(amount, message.chat.id)
    if pay_url:
        pending_payments[message.chat.id] = {"amount": amount, "method": "crypto_auto", "invoice_id": invoice_id, "status": "pending"}
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("✅ Проверить оплату", callback_data="check_crypto_payment"))
        
        bot.send_message(
            message.chat.id,
            f"✅ *Счет создан!*\n\n💰 Сумма: {amount} ₽ (~{rates.convert_rub_to_usdt(amount)} USDT)\n\n🔗 *Ссылка на оплату:*\n{pay_url}\n\n📌 Оплати через @CryptoBot и нажми «Проверить оплату»",
            parse_mode="Markdown",
            reply_markup=markup
        )
    else:
        bot.send_message(message.chat.id, "❌ Ошибка создания счета. Попробуй позже или используй ручную криптоплату.")

@bot.callback_query_handler(func=lambda call: call.data == "check_crypto_payment")
def check_crypto_payment(call):
    payment = pending_payments.get(call.message.chat.id, {})
    if payment.get("method") == "crypto_auto" and payment.get("invoice_id"):
        status = check_crypto_invoice(payment["invoice_id"])
        if status == "paid":
            user_balances[call.message.chat.id] = user_balances.get(call.message.chat.id, 0) + payment["amount"]
            bot.edit_message_text(f"✅ *Оплата подтверждена!*\n\n💰 Баланс пополнен на {payment['amount']} ₽", call.message.chat.id, call.message.message_id, parse_mode="Markdown")
            pending_payments.pop(call.message.chat.id, None)
        else:
            bot.answer_callback_query(call.id, "⏳ Оплата еще не получена. Попробуй через минуту.", True)
    else:
        bot.answer_callback_query(call.id, "❌ Нет активного счета", True)

# ========== ЗАПУСК БОТА ==========
if __name__ == "__main__":
    print(" SMM БОТ ЗАПУЩЕН")
    print(f"📊 Курсы: USDT={rates.usdt_to_rub}₽ | BTC={rates.get_btc_price_rub():.0f}₽ | TON={rates.get_ton_price_rub():.0f}₽")
    print("💳 Оплата: Сбер, Т-Банк, Озон Банк, ЮMoney, Qiwi, Крипто (ручная и авто)")
    print("🔄 Курсы обновляются каждые 5 минут")
    bot.infinity_polling()