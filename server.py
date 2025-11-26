#!/usr/bin/env python3
"""
FastAPI web server for Telegram Session Extractor Bot
Provides health check and keep-alive endpoints for Render deployment
"""

import os
import asyncio
import logging
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse
import uvicorn
from bot import run_bot

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Telegram Session Extractor Bot",
    description="Advanced Telegram session data extraction service",
    version="2.0.0"
)

# Bot status tracking
bot_status = {
    "running": False,
    "start_time": None,
    "last_ping": None,
    "total_pings": 0
}

@app.get("/")
async def root():
    """Root endpoint with service information"""
    return HTMLResponse(content="""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Telegram Session Extractor Bot</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }
            .container { max-width: 800px; margin: 0 auto; background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            .header { text-align: center; color: #2c3e50; margin-bottom: 30px; }
            .status { background: #e8f5e8; padding: 15px; border-radius: 5px; margin: 20px 0; }
            .feature { background: #f8f9fa; padding: 10px; margin: 10px 0; border-left: 4px solid #007bff; }
            .footer { text-align: center; margin-top: 30px; color: #666; }
            .emoji { font-size: 1.2em; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1><span class="emoji">🚀</span> Telegram Session Extractor Bot</h1>
                <p>Advanced session data extraction service</p>
            </div>
            
            <div class="status">
                <h3><span class="emoji">✅</span> Service Status: ONLINE</h3>
                <p>Bot is running and ready to process session files!</p>
            </div>
            
            <h3><span class="emoji">🔥</span> Features:</h3>
            <div class="feature">📊 Complete account information extraction</div>
            <div class="feature">👥 All contacts with verification status</div>
            <div class="feature">📢 Channels & groups with detailed stats</div>
            <div class="feature">📁 Multiple export formats (JSON, CSV, TXT)</div>
            <div class="feature">🛡️ Secure processing with auto-cleanup</div>
            <div class="feature">⚡ Rate limiting for stability</div>
            
            <h3><span class="emoji">📱</span> How to Use:</h3>
            <ol>
                <li>Start the bot on Telegram</li>
                <li>Upload your .session file</li>
                <li>Wait for extraction (30-60 seconds)</li>
                <li>Choose your preferred export format</li>
                <li>Download your data!</li>
            </ol>
            
            <div class="footer">
                <p><span class="emoji">🤖</span> Powered by Python, FastAPI & Telethon</p>
                <p>Deployed on Render with auto-scaling</p>
            </div>
        </div>
    </body>
    </html>
    """)

@app.get("/ping")
async def ping():
    """Health check endpoint for keep-alive"""
    bot_status["last_ping"] = datetime.now().isoformat()
    bot_status["total_pings"] += 1
    
    return JSONResponse({
        "status": "ok",
        "message": "Session Extractor Bot is alive!",
        "timestamp": datetime.now().isoformat(),
        "uptime": str(datetime.now() - datetime.fromisoformat(bot_status["start_time"])) if bot_status["start_time"] else "Unknown",
        "total_pings": bot_status["total_pings"]
    })

@app.get("/health")
async def health_check():
    """Detailed health check endpoint"""
    return JSONResponse({
        "service": "Telegram Session Extractor Bot",
        "version": "2.0.0",
        "status": "healthy",
        "bot_running": bot_status["running"],
        "start_time": bot_status["start_time"],
        "last_ping": bot_status["last_ping"],
        "total_pings": bot_status["total_pings"],
        "timestamp": datetime.now().isoformat(),
        "features": [
            "Session data extraction",
            "Multiple export formats",
            "Rate limiting",
            "Secure processing",
            "Auto-cleanup"
        ]
    })

@app.get("/stats")
async def get_stats():
    """Service statistics endpoint"""
    return JSONResponse({
        "service_stats": {
            "uptime": str(datetime.now() - datetime.fromisoformat(bot_status["start_time"])) if bot_status["start_time"] else "Unknown",
            "total_pings": bot_status["total_pings"],
            "last_activity": bot_status["last_ping"],
            "status": "running" if bot_status["running"] else "stopped"
        },
        "system_info": {
            "python_version": "3.11+",
            "platform": "Render",
            "environment": os.getenv("RENDER", "development")
        }
    })

@app.on_event("startup")
async def startup_event():
    """Initialize service on startup"""
    bot_status["start_time"] = datetime.now().isoformat()
    bot_status["running"] = True
    logger.info("🚀 Session Extractor Bot web server started!")
    
    # Start the Telegram bot in background
    asyncio.create_task(run_bot_async())

async def run_bot_async():
    """Run the Telegram bot asynchronously"""
    try:
        logger.info("🤖 Starting Telegram bot...")
        await asyncio.get_event_loop().run_in_executor(None, run_bot)
    except Exception as e:
        logger.error(f"❌ Bot error: {e}")
        bot_status["running"] = False

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    bot_status["running"] = False
    logger.info("👋 Session Extractor Bot web server shutting down...")

if __name__ == "__main__":
    # Get port from environment (Render sets this)
    port = int(os.getenv("PORT", 8000))
    
    print("=" * 60)
    print("🚀 STARTING SESSION EXTRACTOR BOT SERVER")
    print("=" * 60)
    print(f"🌐 Port: {port}")
    print(f"🔗 Health: http://localhost:{port}/health")
    print(f"📊 Stats: http://localhost:{port}/stats")
    print("=" * 60)
    
    # Run server
    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=port,
        log_level="info",
        access_log=True
    )