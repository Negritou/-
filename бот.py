import os
import random
import json
import time
import logging
import sqlite3
import re
from collections import defaultdict, deque
from datetime import datetime, timedelta
import asyncio

import telebot
from telebot import async_telebot, types
from telebot.async_telebot import AsyncTeleBot

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация (ТОЛЬКО токен бота!)
BOT_TOKEN = '7512135906:AAEKipZZ_2E_bQXAl1AuDInGCTtWfHztP8M'  # Получите у @BotFather

# Настройки бота
CHAIN_LENGTH = 2
MAX_MESSAGE_LENGTH = 1000
ACTIVITY_PROBABILITY = 0.5
RANDOM_MESSAGE_PROBABILITY = 0.2
LEARNING_ENABLED = True
REPLY_PROBABILITY = 0.5  # Шанс ответить реплаем


class MarkovChain:
    def __init__(self, chain_length=2):
        self.chain_length = chain_length
        self.model = defaultdict(lambda: defaultdict(int))
        self.starts = defaultdict(int)
        self.words_count = 0
        self.usernames = set()  # Храним имена пользователей для вставки

    def clean_text(self, text):
        """Очистка текста от лишних символов"""
        if not text:
            return ""

        # Удаляем команды бота
        text = re.sub(r'^/\w+@\w+', '', text)
        text = re.sub(r'^/\w+', '', text)

        # Оставляем буквы, цифры, основные знаки препинания, смайлики и юникод-эмодзи
        # Разрешаем все символы, кроме управляющих и некоторых специальных
        text = re.sub(
            r'[^\w\sа-яА-ЯёЁ.,!?;:()\-@#%^&*_+=<>|/\\~`"\'\[\]{}✅❌⭐🌟🔥❤️😂🤣😊😍😘🥰😎🤩🙄🤔🤐🙂🙃😉😌😔😋😜🤪💪👍👎🙏👌👋👏🙌🤝💅🐶🐱🐭🐹🐰🦊🐻🐼🐨🐯🦁🐮🐷🐸🐒🙈🙉🙊🐔🐧🐦🐤🦆🦅🦉🦇🐺🐗🐴🦄🐝🐛🦋🐌🐞🐜🦟🦗🕷🐢🐍🦎🦂🦀🦑🐙🐚🦠💐🌸🌺🌹🥀🌻🌼🌾🌲🌳🌴🌵🌷🎉🎊🎈✨🌟💫🔥🌈☀️🌙⭐💥💢💤🎵🎶🎤🎧🎼🎹🥁🪗🎷🎺🎸🪕🎻🎲🎯🎳🎮🕹🎰💰💳💵💴💶💷💸💹💎🔗📌📍📎📏📐✂️🗃🗄🗑🔒🔓🔑🔨🪓⛏️⚒️🛠️🗡️💣🏹🛡️🪖⚕️🌡️🩹🩺💊💉🩸🧪🧬🔭🔬🕯️💡🔋🔌⚙️🧰🧲🔧🔨🚪🛏️🛋️🚽🚿🛁🧴🧷🧹🧺🧻🛒🚬⚰️⚱️🗿🪙🪢🪡🧵🩲👖👕🧥👗👘👙🥿👠👡👢🎒👑💍💄🧵🪡]',
            ' ', text, flags=re.IGNORECASE)
        text = re.sub(r'\s+', ' ', text).strip()

        return text.lower()

    def learn_from_text(self, text, username=None):
        """Обучение на тексте, также запоминаем username"""
        if not text:
            return

        if username:
            self.usernames.add(username.lower())

        text = self.clean_text(text)
        words = text.split()

        if len(words) < self.chain_length + 1:
            return

        self.words_count += len(words)

        # Добавляем начало предложения
        start_tuple = tuple(words[:self.chain_length])
        self.starts[start_tuple] += 1

        # Строим цепь Маркова
        for i in range(len(words) - self.chain_length):
            state = tuple(words[i:i + self.chain_length])
            next_word = words[i + self.chain_length]
            self.model[state][next_word] += 1

    def _inject_username(self, sentence_words):
        """Вставляем случайное имя пользователя в предложение с вероятностью 30%"""
        if not self.usernames or random.random() > 0.3:
            return sentence_words

        username = random.choice(list(self.usernames))
        # Вставляем в случайную позицию, но не в конец (чтобы не испортить пунктуацию)
        if len(sentence_words) > 1:
            pos = random.randint(0, len(sentence_words) - 2)
            # Добавляем "@" перед именем, если это упоминание
            if random.random() > 0.5:
                sentence_words.insert(pos, f"@{username}")
            else:
                sentence_words.insert(pos, username)
        return sentence_words

    def generate_sentence(self, max_length=20, start_with=None):
        """Генерация предложения с возможностью вставки имён пользователей и эмодзи"""
        if not self.model:
            return "Я еще не научился говорить. Напишите что-нибудь!"

        try:
            # Выбираем начальное состояние
            if start_with:
                start_words = self.clean_text(start_with).split()[:self.chain_length]
                if len(start_words) >= self.chain_length:
                    current_state = tuple(start_words[-self.chain_length:])
                else:
                    current_state = random.choice(list(self.model.keys()))
            else:
                # Выбираем случайное начало
                if self.starts:
                    current_state = random.choices(
                        list(self.starts.keys()),
                        weights=list(self.starts.values())
                    )[0]
                else:
                    current_state = random.choice(list(self.model.keys()))

            sentence = list(current_state)

            # Генерируем следующие слова
            for _ in range(max_length - len(sentence)):
                if current_state in self.model:
                    next_words = list(self.model[current_state].keys())
                    weights = list(self.model[current_state].values())

                    next_word = random.choices(next_words, weights=weights)[0]
                    sentence.append(next_word)

                    # Обновляем текущее состояние
                    current_state = tuple(sentence[-self.chain_length:])
                else:
                    break

            # Вставляем имя пользователя
            sentence = self._inject_username(sentence)

            # Форматируем предложение
            result = ' '.join(sentence)
            result = result.capitalize()

            # Добавляем пунктуацию или эмодзи
            if not result.endswith(('.', '!', '?', '…')):
                if random.random() < 0.5:
                    result += random.choice(['.', '!', '?', '…'])
                else:
                    # Добавляем случайный эмодзи в конец
                    emoji_list = [
                        '😊', '😂', '🤣', '😍', '🥰', '😎', '🤩', '🙄', '🤔', '🙂', '😉', '😌',
                        '❤️', '🔥', '🌟', '✨', '🎉', '🎊', '🌈', '☀️', '🌙', '⭐', '💥', '👍',
                        '👌', '👋', '👏', '🙌', '💪', '🙏', '💅', '🐶', '🐱', '🦊', '🐼', '🦄',
                        '🍕', '🍦', '🍩', '🍓', '🥑', '🌮', '🍣', '🍷', '☕', '🍵'
                    ]
                    result += ' ' + random.choice(emoji_list)

            return result

        except Exception as e:
            logger.error(f"Error generating sentence: {e}")
            return "Что-то пошло не так..."


class Database:
    def __init__(self, db_path="chat_bot.db"):
        self.db_path = db_path

    def init_db(self):
        """Инициализация базы данных"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER,
                    user_id INTEGER,
                    username TEXT,
                    message_text TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.execute('''
                CREATE TABLE IF NOT EXISTS chat_settings (
                    chat_id INTEGER PRIMARY KEY,
                    learning_enabled BOOLEAN DEFAULT 1,
                    responding_enabled BOOLEAN DEFAULT 1
                )
            ''')
            conn.commit()

    def save_message(self, chat_id, user_id, username, message_text):
        """Сохранение сообщения в базу данных"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    'INSERT INTO messages (chat_id, user_id, username, message_text) VALUES (?, ?, ?, ?)',
                    (chat_id, user_id, username, message_text)
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Error saving message: {e}")

    def get_chat_messages(self, chat_id, limit=1000):
        """Получение сообщений из чата"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    'SELECT message_text FROM messages WHERE chat_id = ? ORDER BY timestamp DESC LIMIT ?',
                    (chat_id, limit)
                )
                rows = cursor.fetchall()
                return [row[0] for row in rows if row[0]]
        except Exception as e:
            logger.error(f"Error getting messages: {e}")
            return []

    def get_all_messages(self, limit=5000):
        """Получение всех сообщений"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    'SELECT message_text FROM messages ORDER BY timestamp DESC LIMIT ?',
                    (limit,)
                )
                rows = cursor.fetchall()
                return [row[0] for row in rows if row[0]]
        except Exception as e:
            logger.error(f"Error getting all messages: {e}")
            return []

    def get_recent_usernames(self, chat_id, limit=50):
        """Получение недавних юзернеймов для использования в генерации"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    'SELECT DISTINCT username FROM messages WHERE chat_id = ? AND username IS NOT NULL AND username != "" ORDER BY timestamp DESC LIMIT ?',
                    (chat_id, limit)
                )
                rows = cursor.fetchall()
                return [row[0] for row in rows if row[0]]
        except Exception as e:
            logger.error(f"Error getting usernames: {e}")
            return []


class ChatBot:
    def __init__(self, token):
        self.bot = AsyncTeleBot(token)
        self.db = Database()
        self.markov_chain = MarkovChain(CHAIN_LENGTH)
        self.chat_activity = defaultdict(lambda: {'last_message': 0, 'message_count': 0})
        self.last_random_message = defaultdict(float)

    def initialize(self):
        """Инициализация бота"""
        self.db.init_db()

        # Загрузка существующих сообщений для обучения
        messages = self.db.get_all_messages(10000)
        for msg in messages:
            self.markov_chain.learn_from_text(msg)

        logger.info(f"Обучено на {self.markov_chain.words_count} словах")

    async def start_bot(self):
        """Запуск бота с обработчиками"""

        @self.bot.message_handler(content_types=['text'])
        async def handle_message(message):
            try:
                chat_id = message.chat.id
                user_id = message.from_user.id
                username = message.from_user.username
                message_text = message.text

                # Игнорируем команды
                if message_text.startswith('/'):
                    return

                # Сохраняем сообщение
                self.db.save_message(chat_id, user_id, username, message_text)

                # Обновляем активность чата
                self.chat_activity[chat_id]['last_message'] = time.time()
                self.chat_activity[chat_id]['message_count'] += 1

                # Обучаемся на сообщении и запоминаем юзернейм
                if LEARNING_ENABLED:
                    self.markov_chain.learn_from_text(message_text, username)

                # С вероятностью отвечаем на сообщение
                if random.random() < ACTIVITY_PROBABILITY:
                    await asyncio.sleep(random.uniform(1, 5))

                    # Иногда начинаем с того же слова
                    start_with = message_text.split()[0] if random.random() < 0.3 else None

                    response = self.markov_chain.generate_sentence(
                        max_length=random.randint(5, 30),
                        start_with=start_with
                    )

                    if response:
                        # С вероятностью 30% отвечаем реплаем
                        if random.random() < REPLY_PROBABILITY and message.message_id:
                            await self.bot.reply_to(message, response)
                        else:
                            await self.bot.send_message(chat_id, response)

                        # Сохраняем собственное сообщение
                        bot_user = await self.bot.get_me()
                        self.db.save_message(chat_id, bot_user.id, bot_user.username or "bot", response)

                # Периодически отправляем случайные сообщения
                await self.send_random_messages(chat_id)

            except Exception as e:
                logger.error(f"Error handling message: {e}")

        # Команда для статистики
        @self.bot.message_handler(commands=['stats'])
        async def stats_command(message):
            chat_id = message.chat.id
            messages_count = len(self.db.get_chat_messages(chat_id))
            words_count = self.markov_chain.words_count

            stats_text = (
                f"📊 Статистика бота:\n"
                f"• Сообщений в чате: {messages_count}\n"
                f"• Всего слов обучено: {words_count}\n"
                f"• Активность чата: {self.chat_activity[chat_id]['message_count']} сообщ.\n"
                f"• Известных пользователей: {len(self.markov_chain.usernames)}"
            )

            await self.bot.send_message(chat_id, stats_text)

        # Команда для генерации сообщения
        @self.bot.message_handler(commands=['generate'])
        async def generate_command(message):
            chat_id = message.chat.id
            response = self.markov_chain.generate_sentence(
                max_length=random.randint(10, 40)
            )
            await self.bot.send_message(chat_id, response)

        # Запускаем фоновую задачу
        asyncio.create_task(self.random_message_task())

        logger.info("Бот запущен!")
        await self.bot.infinity_polling()

    async def send_random_messages(self, chat_id):
        """Отправка случайных сообщений"""
        current_time = time.time()
        last_random = self.last_random_message.get(chat_id, 0)

        if (current_time - last_random > 3600 and
                random.random() < RANDOM_MESSAGE_PROBABILITY):

            # Обновляем список пользователей из базы для этого чата
            recent_usernames = self.db.get_recent_usernames(chat_id)
            for username in recent_usernames:
                self.markov_chain.usernames.add(username.lower())

            response = self.markov_chain.generate_sentence(
                max_length=random.randint(5, 25)
            )

            if response:
                try:
                    await self.bot.send_message(chat_id, response)
                    self.last_random_message[chat_id] = current_time
                    # Сохраняем собственное сообщение
                    bot_user = await self.bot.get_me()
                    self.db.save_message(chat_id, bot_user.id, bot_user.username or "bot", response)
                except Exception as e:
                    logger.error(f"Error sending random message: {e}")

    async def random_message_task(self):
        """Фоновая задача для отправки случайных сообщений"""
        while True:
            try:
                for chat_id in list(self.chat_activity.keys()):
                    if (time.time() - self.chat_activity[chat_id].get('last_message', 0)) < 7200:
                        await self.send_random_messages(chat_id)

                await asyncio.sleep(random.randint(300, 900))

            except Exception as e:
                logger.error(f"Error in random message task: {e}")
                await asyncio.sleep(60)


async def main():
    """Основная функция"""
    bot = ChatBot(BOT_TOKEN)
    bot.initialize()
    await bot.start_bot()


if __name__ == "__main__":
    # Создаем директорию для данных если не существует
    os.makedirs("data", exist_ok=True)

    # Запускаем бота
    asyncio.run(main())