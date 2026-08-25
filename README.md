# Utide CRM

## Architecture

WeCom Bot
→ OpenClaw
→ MCP
→ FastAPI
→ PostgreSQL
→ Sync Engine
→ WeCom SmartSheet

## Setup

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env

## Start API

python -m uvicorn app.api:app --host 127.0.0.1 --port 8000

## Run CRM Sync

python run_sync.py

## Main Tables

- customers
- contacts
- opportunities
- sales_activities

## Branching

Do not develop directly on main.

Use:

feature/*
fix/*
refactor/*

Submit a Pull Request to main.
