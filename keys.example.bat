@echo off
rem ================================================================
rem  AI Zeus API keys - TEMPLATE
rem  1. Copy this file to keys.local.bat (same folder).
rem  2. Paste your keys between = and the closing quote.
rem  keys.local.bat is listed in .gitignore: never commit it.
rem ================================================================
rem Required: DeepSeek (https://platform.deepseek.com -> API keys)
set "DEEPSEEK_API_KEY="
rem Optional: ElevenLabs, for NPC voices in TeamSpeak (https://elevenlabs.io)
set "ELEVENLABS_API_KEY="
rem Optional: OpenRouter, only for roles set to provider "openrouter" in agent\config.json
set "OPENROUTER_API_KEY="
rem Optional: a separate key for the (retired) skill builder
set "CODER_API_KEY="
set "CODER_PROVIDER=anthropic"
set "CODER_MODEL="
