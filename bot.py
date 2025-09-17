import telebot
from telebot import types
import threading
import time
import logging

# ---------- إعدادات ----------
ADMIN_ID = 8009192815  # الآيدي بتاعك
BOT_TOKEN = "8220938245:AAGbp-mIv4lCj6Ylg2NaS9SsRpybasm2Ex0"

logging.basicConfig(
    format='%(asctime)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

bot = telebot.TeleBot(BOT_TOKEN)

# ---------- قواعد البيانات ----------
pending_requests = {}  # {user_id: {"token":..., "groups":{group_id:{messages, delay, file_id}}}}
active_bots = {}       # {user_id: {group_id: SpamBotInstance}}

# ---------- Class للبوت ----------
class SpamBot:
    def __init__(self, user_id, token, target_id, messages, delay, file_id=None):
        self.user_id = user_id
        self.token = token
        self.target_id = target_id
        self.messages = messages
        self.delay = delay
        self.file_id = file_id
        self.running = False
        self.thread = None
        self.sent_count = 0
        self.bot_instance = telebot.TeleBot(token)

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._spam_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def _spam_loop(self):
        while self.running:
            for msg in self.messages:
                if not self.running:
                    break
                try:
                    self.bot_instance.send_message(self.target_id, msg)
                    self.sent_count += 1
                except Exception as e:
                    logging.error(f"خطأ في الإرسال من {self.user_id} للمجموعة {self.target_id}: {e}")
                time.sleep(self.delay)

# ---------- دوال مساعدة ----------
def start_spamming(user_id, token, target_id, messages, delay, file_id=None):
    spam_bot = SpamBot(user_id, token, target_id, messages, delay, file_id)
    spam_bot.start()
    if user_id not in active_bots:
        active_bots[user_id] = {}
    active_bots[user_id][target_id] = spam_bot

def stop_spamming(user_id, target_id=None):
    if user_id in active_bots:
        if target_id:
            bot_data = active_bots[user_id].get(target_id)
            if bot_data:
                bot_data.stop()
                del active_bots[user_id][target_id]
        else:
            for t_id, bot_data in active_bots[user_id].items():
                bot_data.stop()
            del active_bots[user_id]

# ---------- Handlers المستخدم ----------
@bot.message_handler(commands=['start'])
def start_cmd(message):
    bot.reply_to(message, "أهلاً! ابعت توكن البوت بتاعك:")
    bot.register_next_step_handler(message, get_token)

def get_token(message):
    user_id = message.from_user.id
    pending_requests[user_id] = {"token": message.text.strip(), "groups": {}}
    bot.reply_to(message, "ابعت ايدي أو يوزر الجروب اللي عايز البوت يشتغل فيه:")
    bot.register_next_step_handler(message, get_group)

def get_group(message):
    user_id = message.from_user.id
    group_id = message.text.strip()
    pending_requests[user_id]["current_group"] = group_id
    bot.reply_to(message, "ابعت مدة التأخير بين كل رسالة (ثواني):")
    bot.register_next_step_handler(message, get_delay)

def get_delay(message):
    user_id = message.from_user.id
    try:
        delay = float(message.text.strip())
        group_id = pending_requests[user_id]["current_group"]
        pending_requests[user_id]["groups"][group_id] = {"delay": delay}
        bot.reply_to(message, "ابعت ملف TXT فيه الرسائل:")
        bot.register_next_step_handler(message, get_file)
    except ValueError:
        bot.reply_to(message, "❌ المدة لازم تكون رقم. حاول تاني:")

def get_file(message):
    user_id = message.from_user.id
    group_id = pending_requests[user_id]["current_group"]

    if not message.document:
        bot.reply_to(message, "❌ لازم تبعت ملف TXT.")
        return

    try:
        file_info = bot.get_file(message.document.file_id)
        downloaded = bot.download_file(file_info.file_path)
        messages = [line for line in downloaded.decode('utf-8').splitlines() if line.strip()]
        file_id = message.document.file_id
        pending_requests[user_id]["groups"][group_id]["messages"] = messages
        pending_requests[user_id]["groups"][group_id]["file_id"] = file_id
    except Exception as e:
        logging.error(f"خطأ في قراءة الملف من {user_id}: {e}")
        bot.reply_to(message, "❌ حدث خطأ في قراءة الملف.")
        return

    # إرسال للموافقة من الأدمن
    approve_markup = types.InlineKeyboardMarkup()
    approve_markup.add(
        types.InlineKeyboardButton("✅ موافقة", callback_data=f"approve_{user_id}_{group_id}"),
        types.InlineKeyboardButton("❌ رفض", callback_data=f"reject_{user_id}_{group_id}")
    )

    data = pending_requests[user_id]["groups"][group_id]
    try:
        bot.send_message(
            ADMIN_ID,
            f"📩 طلب جديد من {user_id}\nتوكن: {pending_requests[user_id]['token']}\nهدف: {group_id}\nعدد رسائل: {len(data['messages'])}\nتأخير: {data['delay']} ث",
            reply_markup=approve_markup
        )
    except Exception as e:
        logging.error(f"فشل إرسال رسالة للأدمن: {e}")

    bot.reply_to(message, "تم إرسال طلبك للآردآه (MrData). استنى الموافقة ✅")

# ---------- Callback Handlers ----------
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    try:
        parts = call.data.split("_")
        action = parts[0]
        user_id = int(parts[1])
        group_id = parts[2] if len(parts) > 2 else None

        if action in ["approve", "reject"]:
            if call.from_user.id != ADMIN_ID:
                bot.answer_callback_query(call.id, "❌ ليس لديك صلاحية")
                return
            handle_admin_action(user_id, group_id, action, call)

        elif action in ["stop", "info", "forward"]:
            if call.from_user.id != ADMIN_ID:
                bot.answer_callback_query(call.id, "❌ ليس لديك صلاحية")
                return
            handle_admin_bot_action(user_id, group_id, action, call)

    except Exception as e:
        logging.error(f"خطأ في callback: {e}")

def handle_admin_action(user_id, group_id, action, call):
    if action == "approve":
        data = pending_requests[user_id]["groups"][group_id]
        start_spamming(user_id, pending_requests[user_id]['token'], group_id, data['messages'], data['delay'], data['file_id'])
        bot.send_message(user_id, f"✅ تمت الموافقة وبدأ الإرسال في المجموعة {group_id}")
        bot.edit_message_text("✅ تمت الموافقة وبدأ الإرسال", call.message.chat.id, call.message.message_id)
        del pending_requests[user_id]["groups"][group_id]
    else:
        bot.send_message(user_id, f"❌ تم رفض طلبك من الأدمن للمجموعة {group_id}")
        bot.edit_message_text("❌ تم الرفض", call.message.chat.id, call.message.message_id)
        del pending_requests[user_id]["groups"][group_id]

def handle_admin_bot_action(user_id, group_id, action, call):
    bot_data = active_bots.get(user_id, {}).get(group_id)
    if not bot_data:
        bot.edit_message_text("❌ هذا البوت غير نشط حالياً", call.message.chat.id, call.message.message_id)
        return

    if action == "stop":
        bot_data.stop()
        del active_bots[user_id][group_id]
        bot.edit_message_text(f"🛑 تم إيقاف البوت في {group_id}", call.message.chat.id, call.message.message_id)
    elif action == "info":
        text = f"User ID: {user_id}\nGroup: {group_id}\nرسائل مرسلة: {bot_data.sent_count}"
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id)
    elif action == "forward":
        if bot_data.file_id:
            try:
                bot.forward_message(ADMIN_ID, user_id, bot_data.file_id)
            except Exception as e:
                logging.error(f"فشل إعادة توجيه الملف من {user_id}: {e}")

# ---------- أوامر المستخدم ----------
@bot.message_handler(commands=['stop'])
def cmd_stop(message):
    stop_spamming(message.from_user.id)
    bot.reply_to(message, "🛑 تم إيقاف جميع البوتات الخاصة بك.")

# ---------- أوامر الأدمن ----------
@bot.message_handler(commands=['admin'])
def admin_menu(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "❌ ليس لديك صلاحية.")
        return

    markup = types.InlineKeyboardMarkup()
    for user_id, groups in active_bots.items():
        for group_id in groups:
            markup.add(
                types.InlineKeyboardButton(f"📝 معلومات {group_id}", callback_data=f"info_{user_id}_{group_id}"),
                types.InlineKeyboardButton(f"🛑 إيقاف {group_id}", callback_data=f"stop_{user_id}_{group_id}"),
                types.InlineKeyboardButton(f"📂 إعادة توجيه الملف {group_id}", callback_data=f"forward_{user_id}_{group_id}")
            )
    bot.send_message(message.chat.id, "📋 قائمة البوتات النشطة:", reply_markup=markup)

# ---------- تشغيل البوت ----------
logging.info("البوت الاحترافي مع إعادة توجيه الملفات وشغّل /stop شغال ...")
bot.infinity_polling()
