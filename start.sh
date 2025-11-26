#!/bin/bash

# Session Extractor Bot Startup Script
echo "🚀 Starting Telegram Session Extractor Bot..."
echo "=" * 50

# Check if running in production
if [ "$RENDER" = "true" ]; then
    echo "🌐 Production mode detected (Render)"
    echo "🔗 Service URL: $RENDER_URL"
else
    echo "🔧 Development mode"
fi

# Create necessary directories
mkdir -p temp_sessions
mkdir -p output_data

# Set permissions
chmod 755 temp_sessions
chmod 755 output_data

# Check environment variables
if [ -z "$BOT_TOKEN" ]; then
    echo "❌ Error: BOT_TOKEN not set!"
    echo "💡 Set your bot token from @BotFather"
    exit 1
fi

if [ -z "$TELETHON_API_ID" ] || [ -z "$TELETHON_API_HASH" ]; then
    echo "❌ Error: Telethon API credentials not set!"
    echo "💡 Get credentials from https://my.telegram.org/apps"
    exit 1
fi

echo "✅ Environment variables configured"
echo "📁 Directories created"
echo "🔄 Starting server..."

# Start the server
python server.py