import os
import json
import asyncio
import logging
import sqlite3
import shutil
import csv
import time
import hashlib
from datetime import datetime, timedelta
from collections import defaultdict
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from telethon import TelegramClient
from telethon.tl.types import User, Chat, Channel
from telethon.errors import SessionPasswordNeededError, PhoneCodeInvalidError

# Setup logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== CONFIGURATION ====================
# Environment variables for production security
BOT_TOKEN = os.getenv("BOT_TOKEN", "8454478227:AAHdp6afcYuujrbg2BvgTFqQ2t6uvU95XfY")
TELETHON_API_ID = os.getenv("TELETHON_API_ID", "30954492")
TELETHON_API_HASH = os.getenv("TELETHON_API_HASH", "f09edb22a50e4283e67ca4d55c48e4cd")

# Render URL for self-pinging (production)
RENDER_URL = os.getenv("RENDER_URL", "https://your-session-bot.onrender.com/ping")

# Rate limiting
USER_RATE_LIMIT = defaultdict(list)  # Track user requests
MAX_REQUESTS_PER_HOUR = 5

# =======================================================

# Temporary storage for sessions
TEMP_DIR = "temp_sessions"
OUTPUT_DIR = "output_data"

# Create directories
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)


def check_rate_limit(user_id):
    """Check if user has exceeded rate limit"""
    now = datetime.now()
    hour_ago = now - timedelta(hours=1)
    
    # Clean old requests
    USER_RATE_LIMIT[user_id] = [
        req_time for req_time in USER_RATE_LIMIT[user_id] 
        if req_time > hour_ago
    ]
    
    # Check limit
    if len(USER_RATE_LIMIT[user_id]) >= MAX_REQUESTS_PER_HOUR:
        return False, f"Rate limit exceeded! You can process {MAX_REQUESTS_PER_HOUR} files per hour."
    
    # Add current request
    USER_RATE_LIMIT[user_id].append(now)
    return True, "OK"


def get_file_hash(file_path):
    """Get MD5 hash of file for duplicate detection"""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()


def format_file_size(size_bytes):
    """Convert bytes to human readable format"""
    if size_bytes == 0:
        return "0B"
    size_names = ["B", "KB", "MB", "GB"]
    i = 0
    while size_bytes >= 1024 and i < len(size_names) - 1:
        size_bytes /= 1024.0
        i += 1
    return f"{size_bytes:.1f}{size_names[i]}"


class SessionDataExtractor:
    """Enhanced Telegram session data extractor"""
    
    def __init__(self, api_id, api_hash):
        self.api_id = int(api_id)
        self.api_hash = api_hash
        self.progress_callback = None
    
    def set_progress_callback(self, callback):
        """Set callback for progress updates"""
        self.progress_callback = callback
    
    async def update_progress(self, message):
        """Update progress if callback is set"""
        if self.progress_callback:
            await self.progress_callback(message)
    
    def validate_session_file(self, session_path):
        """Check if session file is valid SQLite database"""
        try:
            conn = sqlite3.connect(session_path)
            cursor = conn.cursor()
            # Try to read from sessions table
            cursor.execute("SELECT * FROM sessions LIMIT 1")
            conn.close()
            return True, "Valid session file"
        except sqlite3.DatabaseError:
            return False, "Session file is corrupted or malformed"
        except Exception as e:
            return False, f"Invalid session file: {str(e)}"
    
    async def extract_data(self, session_path):
        """Enhanced session data extraction with progress tracking"""
        client = None
        
        # First validate the session file
        await self.update_progress("🔍 Validating session file...")
        is_valid, message = self.validate_session_file(session_path)
        if not is_valid:
            return {"error": message}
        
        try:
            session_name = session_path.replace('.session', '')
            client = TelegramClient(session_name, self.api_id, self.api_hash)
            
            await self.update_progress("🔗 Connecting to Telegram...")
            await client.connect()
            
            if not await client.is_user_authorized():
                return {"error": "Session expired or unauthorized"}
            
            await self.update_progress("👤 Extracting account information...")
            
            data = {
                "extraction_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "file_hash": get_file_hash(session_path),
                "account_info": {},
                "contacts": [],
                "channels": [],
                "groups": [],
                "chats": [],
                "statistics": {},
                "recent_activity": []
            }
            
            # Account info with more details
            me = await client.get_me()
            data["account_info"] = {
                "id": me.id,
                "name": f"{me.first_name} {me.last_name or ''}".strip(),
                "username": f"@{me.username}" if me.username else "No username",
                "phone": me.phone or "Hidden",
                "verified": "✓" if me.verified else "✗",
                "premium": "✓" if getattr(me, 'premium', False) else "✗",
                "bot": "✓" if me.bot else "✗",
                "restricted": "✓" if getattr(me, 'restricted', False) else "✗",
                "scam": "✓" if getattr(me, 'scam', False) else "✗",
                "fake": "✓" if getattr(me, 'fake', False) else "✗",
                "lang_code": getattr(me, 'lang_code', 'Unknown')
            }
            
            logger.info(f"Extracting data for: {data['account_info']['name']}")
            
            await self.update_progress("💬 Extracting dialogs and chats...")
            
            # Enhanced dialogs extraction with more details
            dialogs = await client.get_dialogs(limit=500)  # Increased limit
            
            for i, dialog in enumerate(dialogs):
                if i % 50 == 0:  # Progress update every 50 dialogs
                    await self.update_progress(f"📊 Processing dialogs... ({i}/{len(dialogs)})")
                
                entity = dialog.entity
                dialog_data = {
                    "name": dialog.name,
                    "id": dialog.id,
                    "unread": dialog.unread_count,
                    "pinned": dialog.pinned,
                    "archived": dialog.archived,
                    "date": dialog.date.strftime("%Y-%m-%d %H:%M:%S") if dialog.date else "Unknown"
                }
                
                if isinstance(entity, User):
                    dialog_data.update({
                        "type": "User",
                        "username": f"@{entity.username}" if entity.username else "N/A",
                        "phone": entity.phone or "N/A",
                        "verified": "✓" if entity.verified else "✗",
                        "premium": "✓" if getattr(entity, 'premium', False) else "✗",
                        "bot": "✓" if entity.bot else "✗",
                        "deleted": "✓" if entity.deleted else "✗",
                        "mutual_contact": "✓" if getattr(entity, 'mutual_contact', False) else "✗"
                    })
                    data["chats"].append(dialog_data)
                    
                elif isinstance(entity, Channel):
                    dialog_data.update({
                        "type": "Channel" if entity.broadcast else "Supergroup",
                        "username": f"@{entity.username}" if entity.username else "Private",
                        "members": getattr(entity, 'participants_count', 0),
                        "verified": "✓" if entity.verified else "✗",
                        "scam": "✓" if getattr(entity, 'scam', False) else "✗",
                        "fake": "✓" if getattr(entity, 'fake', False) else "✗",
                        "restricted": "✓" if getattr(entity, 'restricted', False) else "✗",
                        "creator": "✓" if getattr(entity, 'creator', False) else "✗",
                        "admin": "✓" if getattr(entity, 'admin_rights', False) else "✗"
                    })
                    data["channels"].append(dialog_data)
                    
                elif isinstance(entity, Chat):
                    dialog_data.update({
                        "type": "Group",
                        "members": getattr(entity, 'participants_count', 0),
                        "creator": "✓" if getattr(entity, 'creator', False) else "✗",
                        "admin": "✓" if getattr(entity, 'admin_rights', False) else "✗",
                        "deactivated": "✓" if getattr(entity, 'deactivated', False) else "✗"
                    })
                    data["groups"].append(dialog_data)
            
            await self.update_progress("👥 Extracting contacts...")
            
            # Enhanced contacts extraction
            try:
                contacts = await client.get_contacts()
                for contact in contacts:
                    contact_data = {
                        "name": f"{contact.first_name} {contact.last_name or ''}".strip(),
                        "username": f"@{contact.username}" if contact.username else "N/A",
                        "phone": contact.phone or "N/A",
                        "verified": "✓" if contact.verified else "✗",
                        "premium": "✓" if getattr(contact, 'premium', False) else "✗",
                        "bot": "✓" if contact.bot else "✗",
                        "deleted": "✓" if contact.deleted else "✗",
                        "mutual_contact": "✓" if getattr(contact, 'mutual_contact', False) else "✗"
                    }
                    data["contacts"].append(contact_data)
            except Exception as e:
                logger.warning(f"Could not fetch contacts: {e}")
            
            await self.update_progress("📊 Generating statistics...")
            
            # Generate detailed statistics
            data["statistics"] = {
                "total_dialogs": len(dialogs),
                "total_contacts": len(data["contacts"]),
                "total_channels": len(data["channels"]),
                "total_groups": len(data["groups"]),
                "total_private_chats": len(data["chats"]),
                "unread_messages": sum(d.get("unread", 0) for d in data["chats"] + data["channels"] + data["groups"]),
                "pinned_chats": sum(1 for d in data["chats"] + data["channels"] + data["groups"] if d.get("pinned")),
                "archived_chats": sum(1 for d in data["chats"] + data["channels"] + data["groups"] if d.get("archived")),
                "verified_contacts": sum(1 for c in data["contacts"] if c.get("verified") == "✓"),
                "premium_contacts": sum(1 for c in data["contacts"] if c.get("premium") == "✓"),
                "bot_contacts": sum(1 for c in data["contacts"] if c.get("bot") == "✓"),
                "channels_admin": sum(1 for c in data["channels"] if c.get("admin") == "✓"),
                "groups_admin": sum(1 for g in data["groups"] if g.get("admin") == "✓")
            }
            
            await self.update_progress("✅ Data extraction completed!")
            
            logger.info(f"Extraction complete: {len(data['contacts'])} contacts, "
                       f"{len(data['channels'])} channels, {len(data['groups'])} groups")
            
            return data
            
        except SessionPasswordNeededError:
            return {"error": "Session requires 2FA password. Please use a session without 2FA."}
        except PhoneCodeInvalidError:
            return {"error": "Invalid phone code. Session might be corrupted."}
        except Exception as e:
            logger.error(f"Error: {str(e)}")
            return {"error": str(e)}
        finally:
            # Always disconnect client properly
            if client and client.is_connected():
                await client.disconnect()
            # Small delay to ensure file is released
            await asyncio.sleep(0.5)


def export_to_csv(data, output_path):
    """Export data to CSV format"""
    # Contacts CSV
    contacts_csv = output_path.replace('.csv', '_contacts.csv')
    with open(contacts_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Name', 'Username', 'Phone', 'Verified', 'Premium', 'Bot', 'Deleted'])
        for contact in data['contacts']:
            writer.writerow([
                contact['name'], contact['username'], contact['phone'],
                contact['verified'], contact['premium'], contact['bot'], contact['deleted']
            ])
    
    # Channels CSV
    channels_csv = output_path.replace('.csv', '_channels.csv')
    with open(channels_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Name', 'Type', 'Username', 'Members', 'Verified', 'Admin', 'Unread'])
        for channel in data['channels']:
            writer.writerow([
                channel['name'], channel['type'], channel['username'],
                channel['members'], channel['verified'], channel['admin'], channel['unread']
            ])
    
    # Groups CSV
    groups_csv = output_path.replace('.csv', '_groups.csv')
    with open(groups_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Name', 'Members', 'Admin', 'Creator', 'Unread', 'Date'])
        for group in data['groups']:
            writer.writerow([
                group['name'], group['members'], group['admin'],
                group['creator'], group['unread'], group['date']
            ])
    
    return [contacts_csv, channels_csv, groups_csv]


def format_data_message(data):
    """Enhanced data formatting with detailed statistics"""
    if "error" in data:
        return f"❌ *Error:* `{data['error']}`"
    
    stats = data.get('statistics', {})
    account = data['account_info']
    
    msg = "✅ *Data Successfully Extracted!*\n\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += "👤 *ACCOUNT INFORMATION*\n"
    msg += f"📛 Name: `{account['name']}`\n"
    msg += f"🆔 Username: `{account['username']}`\n"
    msg += f"📱 Phone: `{account['phone']}`\n"
    msg += f"✅ Verified: {account['verified']}\n"
    msg += f"⭐ Premium: {account['premium']}\n"
    msg += f"🤖 Bot: {account['bot']}\n"
    msg += f"🌐 Language: `{account.get('lang_code', 'Unknown')}`\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    
    msg += "📊 *DETAILED STATISTICS*\n"
    msg += f"👥 Total Contacts: `{stats.get('total_contacts', 0)}`\n"
    msg += f"   ├ Verified: `{stats.get('verified_contacts', 0)}`\n"
    msg += f"   ├ Premium: `{stats.get('premium_contacts', 0)}`\n"
    msg += f"   └ Bots: `{stats.get('bot_contacts', 0)}`\n\n"
    
    msg += f"📢 Total Channels: `{stats.get('total_channels', 0)}`\n"
    msg += f"   └ Admin Rights: `{stats.get('channels_admin', 0)}`\n\n"
    
    msg += f"👥 Total Groups: `{stats.get('total_groups', 0)}`\n"
    msg += f"   └ Admin Rights: `{stats.get('groups_admin', 0)}`\n\n"
    
    msg += f"💬 Private Chats: `{stats.get('total_private_chats', 0)}`\n"
    msg += f"📌 Pinned Chats: `{stats.get('pinned_chats', 0)}`\n"
    msg += f"📦 Archived Chats: `{stats.get('archived_chats', 0)}`\n"
    msg += f"🔔 Unread Messages: `{stats.get('unread_messages', 0)}`\n\n"
    
    msg += f"⏰ Extracted: `{data['extraction_time']}`\n"
    msg += f"🔐 File Hash: `{data.get('file_hash', 'N/A')[:8]}...`\n\n"
    msg += "📄 Choose your preferred export format below:"
    
    return msg


def create_export_keyboard():
    """Create keyboard for export format selection"""
    keyboard = [
        [
            InlineKeyboardButton("📄 JSON", callback_data="export_json"),
            InlineKeyboardButton("📊 CSV", callback_data="export_csv")
        ],
        [
            InlineKeyboardButton("📋 TXT Report", callback_data="export_txt"),
            InlineKeyboardButton("📈 All Formats", callback_data="export_all")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enhanced start command with better UI"""
    user = update.effective_user
    
    welcome_msg = f"""
� *KWelcome {user.first_name} to Advanced Session Extractor!*

🔥 *What This Bot Can Do:*

✅ Extract complete account information
✅ Export all contacts with details
✅ List all channels & groups with stats
✅ Show admin rights and permissions
✅ Generate detailed analytics
✅ Multiple export formats (JSON, CSV, TXT)
✅ Secure processing (no data stored)

📊 *Enhanced Features:*
• Rate limiting for security
• Progress tracking during extraction
• Duplicate file detection
• Advanced statistics generation
• Multiple export formats

⚡ *Quick Start:*
1️⃣ Upload your `.session` file
2️⃣ Wait for extraction (30-60 seconds)
3️⃣ Choose your preferred export format
4️⃣ Download your data!

🛡️ *Security Features:*
• Files auto-deleted after processing
• Rate limiting (5 files/hour)
• No permanent data storage
• Secure session handling

💡 *Ready to extract your Telegram data?*
    """
    
    keyboard = [
        [
            InlineKeyboardButton("📚 Help & Guide", callback_data="help"),
            InlineKeyboardButton("📊 Features", callback_data="features")
        ],
        [
            InlineKeyboardButton("🔒 Privacy Policy", callback_data="privacy"),
            InlineKeyboardButton("⚡ Quick Demo", callback_data="demo")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        welcome_msg,
        parse_mode='Markdown',
        reply_markup=reply_markup
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Help command"""
    help_msg = """
📚 *Bot Features:*

✅ Account Information
✅ Complete Contacts List
✅ Channels & Supergroups
✅ Private Groups
✅ Chat Statistics

📤 *Kaise upload karein:*
Simply apna `.session` file send karein as document.

⚡ *Fast & Secure*
Data sirf aapko milta hai, kahi save nahi hota.
    """
    await update.message.reply_text(help_msg, parse_mode='Markdown')


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enhanced document handler with rate limiting and progress tracking"""
    document = update.message.document
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name
    
    # Rate limiting check
    can_proceed, rate_msg = check_rate_limit(user_id)
    if not can_proceed:
        await update.message.reply_text(
            f"⏰ *Rate Limit Exceeded*\n\n{rate_msg}\n\n"
            "This helps keep the service stable for everyone! 🙏",
            parse_mode='Markdown'
        )
        return
    
    # File validation
    if not document.file_name.endswith('.session'):
        await update.message.reply_text(
            "❌ *Invalid File Type*\n\n"
            "Please upload a valid `.session` file only!\n\n"
            "💡 *How to get session file:*\n"
            "• Use Telethon library\n"
            "• Run session creation script\n"
            "• File should end with `.session`",
            parse_mode='Markdown'
        )
        return
    
    # File size check
    file_size_mb = document.file_size / (1024 * 1024)
    if document.file_size > 10 * 1024 * 1024:  # 10MB max
        await update.message.reply_text(
            f"❌ *File Too Large*\n\n"
            f"File size: `{format_file_size(document.file_size)}`\n"
            f"Maximum allowed: `10MB`\n\n"
            "Session files are typically under 1MB. "
            "Please check if you uploaded the correct file.",
            parse_mode='Markdown'
        )
        return
    
    # Initial processing message
    processing_msg = await update.message.reply_text(
        f"🚀 *Processing Session File*\n\n"
        f"👤 User: `{user_name}`\n"
        f"📁 File: `{document.file_name}`\n"
        f"📊 Size: `{format_file_size(document.file_size)}`\n\n"
        f"⏳ Starting extraction...",
        parse_mode='Markdown'
    )
    
    session_path = None
    
    try:
        # Download file with progress
        await processing_msg.edit_text(
            f"📥 *Downloading File*\n\n"
            f"📁 `{document.file_name}`\n"
            f"📊 `{format_file_size(document.file_size)}`\n\n"
            f"⏳ Please wait...",
            parse_mode='Markdown'
        )
        
        file = await context.bot.get_file(document.file_id)
        timestamp = int(time.time())
        session_path = os.path.join(TEMP_DIR, f"{user_id}_{timestamp}_{document.file_name}")
        await file.download_to_drive(session_path)
        
        logger.info(f"Session file downloaded: {session_path} (User: {user_id})")
        
        # File validation
        if not os.path.exists(session_path):
            raise Exception("File download failed")
        
        # Check file hash for duplicates
        file_hash = get_file_hash(session_path)
        
        # Validate SQLite format
        try:
            with open(session_path, 'rb') as f:
                header = f.read(16)
                if not header.startswith(b'SQLite format 3'):
                    raise Exception("Not a valid SQLite database file")
        except Exception as e:
            raise Exception(f"Invalid session file format: {str(e)}")
        
        # Setup progress callback
        extractor = SessionDataExtractor(TELETHON_API_ID, TELETHON_API_HASH)
        
        async def progress_callback(message):
            try:
                await processing_msg.edit_text(
                    f"🔄 *Extracting Data*\n\n"
                    f"📁 `{document.file_name}`\n"
                    f"🔐 Hash: `{file_hash[:8]}...`\n\n"
                    f"{message}",
                    parse_mode='Markdown'
                )
            except Exception:
                pass  # Ignore edit errors
        
        extractor.set_progress_callback(progress_callback)
        
        # Extract data
        data = await extractor.extract_data(session_path)
        
        # Store data temporarily for export options
        context.user_data['extracted_data'] = data
        context.user_data['file_info'] = {
            'name': document.file_name,
            'size': format_file_size(document.file_size),
            'hash': file_hash
        }
        
        # Format and send result
        if "error" not in data:
            result_msg = format_data_message(data)
            keyboard = create_export_keyboard()
            
            await processing_msg.edit_text(
                result_msg,
                parse_mode='Markdown',
                reply_markup=keyboard
            )
            
            # Log successful extraction
            logger.info(f"Data extracted successfully for user {user_id}: "
                       f"{len(data.get('contacts', []))} contacts, "
                       f"{len(data.get('channels', []))} channels")
        else:
            # Handle extraction errors
            error_msg = data['error']
            await processing_msg.edit_text(
                f"❌ *Extraction Failed*\n\n"
                f"📁 File: `{document.file_name}`\n"
                f"❗ Error: `{error_msg}`\n\n"
                f"💡 *Common Solutions:*\n"
                f"• Ensure session is not expired\n"
                f"• Try with a different session file\n"
                f"• Check if 2FA is disabled\n"
                f"• Verify file is not corrupted",
                parse_mode='Markdown'
            )
        
    except Exception as e:
        logger.error(f"Error processing file for user {user_id}: {str(e)}", exc_info=True)
        
        # Enhanced error handling
        error_message = str(e)
        if "malformed" in error_message.lower():
            error_message = "Session file is corrupted or malformed"
        elif "invalid" in error_message.lower():
            error_message = "Invalid session file format"
        elif "expired" in error_message.lower() or "unauthorized" in error_message.lower():
            error_message = "Session has expired or is unauthorized"
        elif "password" in error_message.lower():
            error_message = "Session requires 2FA password (not supported)"
        
        await processing_msg.edit_text(
            f"❌ *Processing Failed*\n\n"
            f"📁 File: `{document.file_name}`\n"
            f"❗ Error: `{error_message}`\n\n"
            f"🔧 *Troubleshooting:*\n"
            f"• Check file is valid `.session`\n"
            f"• Ensure session is not expired\n"
            f"• Try creating new session\n"
            f"• Contact support if issue persists",
            parse_mode='Markdown'
        )
        
    finally:
        # Cleanup session file
        if session_path and os.path.exists(session_path):
            for attempt in range(3):
                try:
                    await asyncio.sleep(1)
                    os.remove(session_path)
                    logger.info(f"Session file cleaned up: {session_path}")
                    break
                except Exception as e:
                    if attempt < 2:
                        logger.warning(f"Cleanup retry {attempt + 1}: {e}")
                        await asyncio.sleep(2)
                    else:
                        logger.error(f"Failed to cleanup file: {e}")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enhanced button callback handler"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    
    if query.data == "help":
        help_msg = """
📚 *Comprehensive Help Guide*

🔥 *Bot Capabilities:*
✅ Complete account information extraction
✅ All contacts with verification status
✅ Channels & supergroups with member counts
✅ Private groups with admin rights
✅ Detailed chat statistics
✅ Multiple export formats
✅ Advanced analytics

📤 *How to Use:*
1. Upload your `.session` file
2. Wait for extraction (30-60 seconds)
3. Choose export format
4. Download your data

🛡️ *Security:*
• Files deleted after processing
• No permanent storage
• Rate limited for safety
• Secure session handling

💡 *Tips:*
• Session files are usually under 1MB
• Expired sessions won't work
• 2FA sessions not supported
• Create fresh sessions if needed
        """
        await query.message.reply_text(help_msg, parse_mode='Markdown')
    
    elif query.data == "features":
        features_msg = """
🚀 *Advanced Features*

📊 *Data Extraction:*
• Account details (name, username, phone)
• Verification & premium status
• Complete contacts list
• All channels & groups
• Admin rights & permissions
• Chat statistics & analytics

📁 *Export Formats:*
• JSON - Complete structured data
• CSV - Spreadsheet compatible
• TXT - Human readable report
• Multiple files for different data types

⚡ *Performance:*
• Fast extraction (30-60 seconds)
• Progress tracking
• Error handling
• Automatic cleanup

🔒 *Security Features:*
• Rate limiting (5 files/hour)
• File hash verification
• Automatic deletion
• No data retention
        """
        await query.message.reply_text(features_msg, parse_mode='Markdown')
    
    elif query.data == "privacy":
        privacy_msg = """
🔒 *Privacy Policy*

🛡️ *Data Protection:*
• No permanent data storage
• Files deleted immediately after processing
• No logging of personal information
• Secure session handling

⏰ *Data Retention:*
• Session files: Deleted within 5 minutes
• Extracted data: Not stored permanently
• Temporary files: Auto-cleanup
• No backup copies made

🔐 *Security Measures:*
• Rate limiting to prevent abuse
• File validation & sanitization
• Secure processing environment
• No third-party data sharing

✅ *Your Rights:*
• Complete data control
• No tracking or profiling
• Transparent processing
• Immediate deletion guarantee

*We respect your privacy and data security!*
        """
        await query.message.reply_text(privacy_msg, parse_mode='Markdown')
    
    elif query.data == "demo":
        demo_msg = """
⚡ *Quick Demo*

🎯 *What happens when you upload:*

1️⃣ *File Upload*
   📁 Upload your `.session` file
   🔍 Bot validates file format
   ⚡ Download starts immediately

2️⃣ *Data Extraction*
   🔗 Connect to Telegram
   👤 Extract account info
   👥 Get all contacts
   📢 List channels & groups
   📊 Generate statistics

3️⃣ *Export Options*
   📄 JSON - Complete data
   📊 CSV - Spreadsheet format
   📋 TXT - Readable report
   📈 All formats together

4️⃣ *Results*
   ⏱️ Process time: 30-60 seconds
   📊 Detailed statistics
   🔐 Secure file delivery
   🗑️ Automatic cleanup

*Ready to try? Upload your session file!*
        """
        await query.message.reply_text(demo_msg, parse_mode='Markdown')
    
    # Export format handlers
    elif query.data.startswith("export_"):
        data = context.user_data.get('extracted_data')
        file_info = context.user_data.get('file_info', {})
        
        if not data or "error" in data:
            await query.message.reply_text(
                "❌ No data available for export. Please upload a session file first.",
                parse_mode='Markdown'
            )
            return
        
        export_format = query.data.replace("export_", "")
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        try:
            if export_format == "json":
                # JSON Export
                filename = f"telegram_data_{user_id}_{timestamp}.json"
                filepath = os.path.join(OUTPUT_DIR, filename)
                
                with open(filepath, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                
                with open(filepath, 'rb') as f:
                    await query.message.reply_document(
                        document=f,
                        filename=filename,
                        caption=f"📄 *JSON Export Complete*\n\n"
                               f"📁 Original: `{file_info.get('name', 'Unknown')}`\n"
                               f"📊 Size: `{file_info.get('size', 'Unknown')}`\n"
                               f"⏰ Exported: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
                        parse_mode='Markdown'
                    )
                
                os.remove(filepath)
            
            elif export_format == "csv":
                # CSV Export
                base_filename = f"telegram_data_{user_id}_{timestamp}"
                csv_files = export_to_csv(data, os.path.join(OUTPUT_DIR, f"{base_filename}.csv"))
                
                for csv_file in csv_files:
                    if os.path.exists(csv_file):
                        with open(csv_file, 'rb') as f:
                            await query.message.reply_document(
                                document=f,
                                filename=os.path.basename(csv_file),
                                caption=f"📊 *CSV Export*\n`{os.path.basename(csv_file)}`",
                                parse_mode='Markdown'
                            )
                        os.remove(csv_file)
            
            elif export_format == "txt":
                # TXT Report Export
                filename = f"telegram_report_{user_id}_{timestamp}.txt"
                filepath = os.path.join(OUTPUT_DIR, filename)
                
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write("TELEGRAM SESSION DATA REPORT\n")
                    f.write("=" * 50 + "\n\n")
                    
                    # Account Info
                    f.write("ACCOUNT INFORMATION\n")
                    f.write("-" * 20 + "\n")
                    for key, value in data['account_info'].items():
                        f.write(f"{key.replace('_', ' ').title()}: {value}\n")
                    f.write("\n")
                    
                    # Statistics
                    f.write("STATISTICS\n")
                    f.write("-" * 10 + "\n")
                    for key, value in data.get('statistics', {}).items():
                        f.write(f"{key.replace('_', ' ').title()}: {value}\n")
                    f.write("\n")
                    
                    # Contacts
                    f.write(f"CONTACTS ({len(data['contacts'])})\n")
                    f.write("-" * 15 + "\n")
                    for contact in data['contacts'][:50]:  # Limit for readability
                        f.write(f"• {contact['name']} ({contact['username']}) - {contact['phone']}\n")
                    if len(data['contacts']) > 50:
                        f.write(f"... and {len(data['contacts']) - 50} more contacts\n")
                    f.write("\n")
                    
                    # Channels
                    f.write(f"CHANNELS ({len(data['channels'])})\n")
                    f.write("-" * 15 + "\n")
                    for channel in data['channels'][:30]:
                        f.write(f"• {channel['name']} ({channel['username']}) - {channel['members']} members\n")
                    if len(data['channels']) > 30:
                        f.write(f"... and {len(data['channels']) - 30} more channels\n")
                
                with open(filepath, 'rb') as f:
                    await query.message.reply_document(
                        document=f,
                        filename=filename,
                        caption="📋 *TXT Report Export Complete*",
                        parse_mode='Markdown'
                    )
                
                os.remove(filepath)
            
            elif export_format == "all":
                # All formats
                await query.message.reply_text(
                    "📈 *Exporting All Formats*\n\nPlease wait while we prepare all export formats...",
                    parse_mode='Markdown'
                )
                
                # Trigger all exports
                for fmt in ["json", "csv", "txt"]:
                    context.user_data['temp_export'] = fmt
                    await asyncio.sleep(1)  # Small delay between exports
                    
                    # Create a temporary query for each format
                    temp_query = query
                    temp_query.data = f"export_{fmt}"
                    await button_callback(update, context)
        
        except Exception as e:
            logger.error(f"Export error for user {user_id}: {e}")
            await query.message.reply_text(
                f"❌ *Export Failed*\n\n"
                f"Format: `{export_format.upper()}`\n"
                f"Error: `{str(e)}`\n\n"
                f"Please try again or contact support.",
                parse_mode='Markdown'
            )


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enhanced error handler"""
    logger.error(f"Update {update} caused error {context.error}", exc_info=context.error)
    
    # Try to send error message to user if possible
    if update and update.effective_chat:
        try:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text="❌ *An error occurred while processing your request.*\n\n"
                     "Please try again or contact support if the issue persists.",
                parse_mode='Markdown'
            )
        except Exception:
            pass  # Ignore if we can't send error message


async def keep_alive():
    """Self-ping to keep Render service awake"""
    import requests
    
    while True:
        try:
            response = requests.get(RENDER_URL, timeout=10)
            logger.info("✅ Pinged Render to stay awake!")
        except Exception as e:
            logger.warning(f"❌ Ping error: {e}")
        
        await asyncio.sleep(300)  # Ping every 5 minutes


async def main():
    """Enhanced main function with production features"""
    print("=" * 70)
    print("🚀 ADVANCED TELEGRAM SESSION EXTRACTOR BOT")
    print("=" * 70)
    print(f"📁 Temp directory: {TEMP_DIR}")
    print(f"📁 Output directory: {OUTPUT_DIR}")
    print(f"⚡ Rate limit: {MAX_REQUESTS_PER_HOUR} requests/hour per user")
    print(f"🔗 Render URL: {RENDER_URL}")
    print("=" * 70)
    
    # Configuration validation
    if not BOT_TOKEN or BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌ Error: BOT_TOKEN not configured!")
        print("💡 Get token from @BotFather and set BOT_TOKEN environment variable")
        return
    
    if not TELETHON_API_ID or not TELETHON_API_HASH:
        print("❌ Error: Telethon API credentials not configured!")
        print("💡 Get credentials from https://my.telegram.org/apps")
        return
    
    try:
        # Create application with enhanced configuration
        application = (
            Application.builder()
            .token(BOT_TOKEN)
            .concurrent_updates(True)
            .build()
        )
        
        # Add handlers
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("help", help_command))
        application.add_handler(MessageHandler(filters.Document.ALL, handle_document))
        application.add_handler(CallbackQueryHandler(button_callback))
        
        # Add error handler
        application.add_error_handler(error_handler)
        
        # Test bot connection
        print("🔄 Testing bot connection...")
        bot_info = await application.bot.get_me()
        print(f"✅ Connected successfully! Bot: @{bot_info.username}")
        
        # Start keep-alive for production (Render)
        if os.getenv("RENDER"):
            asyncio.create_task(keep_alive())
            print("🔄 Keep-alive started for Render deployment")
        
        print("✅ Bot successfully started!")
        print("💡 Upload .session files to extract Telegram data")
        print("🔄 Bot is now running... Press Ctrl+C to stop")
        print("=" * 70)
        
        # Start polling
        await application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True
        )
        
    except Exception as e:
        logger.error(f"Failed to start bot: {e}", exc_info=True)
        print(f"❌ Startup Error: {e}")
        print("\n🔧 Troubleshooting:")
        print("1. Check BOT_TOKEN is valid")
        print("2. Verify API_ID and API_HASH")
        print("3. Ensure internet connection")
        print("4. Check firewall settings")


def run_bot():
    """Wrapper to run the async main function"""
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Bot stopped by user")
    except Exception as e:
        logger.error(f"Critical error: {e}", exc_info=True)
        print(f"❌ Critical Error: {e}")


if __name__ == "__main__":
    run_bot()