FabioLottoBot — Deploy rapido con Webhook (Render/Railway)
==========================================================

1) Crea un *nuovo repository* su GitHub e carica questi file.
2) Su Render.com: New -> Web Service -> Connect repository.
3) Impostazioni:
   - Build command: pip install -r requirements.txt
   - Start command: python FabioLottoBot_webhook.py
   - Environment: aggiungi variabili
       BOT_TOKEN     = <il token di BotFather>
       WEBHOOK_BASE  = https://<nome-servizio>.onrender.com
       WEBHOOK_PATH  = /webhook
4) Deploy. Poi apri la chat del tuo bot su Telegram e invia /start.

Note:
- Il servizio deve essere pubblico (HTTPS valido). Render fornisce HTTPS automaticamente.
- I file dati (storico.csv, report.pdf) sono salvati nel filesystem dell'istanza.
