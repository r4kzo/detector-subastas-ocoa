#!/usr/bin/env python3
"""
🔍 Detector de Subastas en San José de Ocoa
Raspa las secciones de avisos legales de periódicos dominicanos,
analiza con Claude API y envía email si encuentra subastas en Ocoa.
"""

import os
import json
import smtplib
import requests
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from bs4 import BeautifulSoup

# ─── CONFIGURACIÓN ────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
GMAIL_USER        = os.environ.get("GMAIL_USER", "")        # tu@gmail.com
GMAIL_APP_PASS    = os.environ.get("GMAIL_APP_PASS", "")    # contraseña de app Gmail
EMAIL_DESTINO     = os.environ.get("EMAIL_DESTINO", "")     # donde recibes el email
BUSQUEDA          = os.environ.get("BUSQUEDA", "subastas en san jose de ocoa")

# ─── PERIÓDICOS Y SUS URLS DE AVISOS LEGALES ──────────────────────
PERIODICOS = [
    {
        "nombre": "Listín Diario",
        "url": "https://listindiario.com/la-republica/avisos-legales",
        "selector": "article, .article-body, .nota-content, .entry-content, p",
    },
    {
        "nombre": "El Caribe",
        "url": "https://www.elcaribe.com.do/pais/avisos-legales/",
        "selector": "article, .article-body, .post-content, p",
    },
    {
        "nombre": "Diario Libre",
        "url": "https://www.diariolibre.com/seccion/avisos-legales",
        "selector": "article, .article-content, .nota-content, p",
    },
    {
        "nombre": "El Nacional",
        "url": "https://elnacional.com.do/category/avisos-legales/",
        "selector": "article, .entry-content, .post-content, p",
    },
    {
        "nombre": "El Nuevo Diario",
        "url": "https://elnuevodiario.com.do/category/legal/",
        "selector": "article, .article-body, .entry-content, p",
    },
    {
        "nombre": "Hoy",
        "url": "https://hoy.com.do/category/avisos-legales/",
        "selector": "article, .entry-content, .post-content, p",
    },
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-DO,es;q=0.9,en;q=0.8",
}


# ─── FUNCIONES ────────────────────────────────────────────────────

def raspar_periodico(periodico: dict) -> str:
    """Descarga y extrae el texto de avisos legales de un periódico."""
    try:
        resp = requests.get(periodico["url"], headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        # Eliminar scripts, estilos y nav
        for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
            tag.decompose()

        # Extraer texto de los selectores indicados
        elementos = soup.select(periodico["selector"])
        texto = "\n".join(e.get_text(separator=" ", strip=True) for e in elementos)

        # Limitar a 15,000 caracteres para no gastar demasiados tokens
        return texto[:15000] if texto else "(Sin contenido extraído)"

    except Exception as e:
        return f"(Error al acceder: {e})"


def analizar_con_claude(texto: str, nombre_periodico: str, busqueda: str) -> dict:
    """Envía el texto a Claude API y extrae resultados relevantes."""

    system_prompt = """Eres un asistente experto en analizar avisos legales de periódicos dominicanos.
Tu tarea es entender el CONCEPTO detrás de la búsqueda y encontrar toda información relevante,
aunque las palabras exactas no aparezcan. Por ejemplo:
- "subastas en san jose de ocoa" → busca remates, licitaciones, adjudicaciones, 
  ventas forzosas, embargos inmobiliarios... EN San José de Ocoa o provincia Ocoa.
Responde ÚNICAMENTE con JSON válido, sin backticks ni texto adicional."""

    user_prompt = f"""El usuario busca: "{busqueda}"
Periódico: {nombre_periodico}

Analiza este texto y encuentra TODO lo relevante para esa búsqueda:

{texto}

Responde con este JSON exacto:
{{
  "resultados": [
    {{
      "titulo": "descripción corta",
      "tipo": "Subasta | Licitación | Remate | Adjudicación | Otro",
      "descripcion": "texto completo del aviso",
      "fecha": "fecha si aparece",
      "lugar": "lugar específico",
      "contacto": "teléfono o entidad",
      "relevancia": 5
    }}
  ]
}}
Si no hay nada relevante devuelve: {{"resultados": []}}"""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "Content-Type": "application/json",
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": "claude-sonnet-4-20250514",
                "max_tokens": 1500,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        raw = resp.json()["content"][0]["text"]
        clean = raw.replace("```json", "").replace("```", "").strip()
        return json.loads(clean)

    except Exception as e:
        return {"resultados": [], "error": str(e)}


def construir_email_html(todos_resultados: list, busqueda: str, fecha: str) -> tuple:
    """Construye el email HTML con los resultados."""
    total = sum(len(r["resultados"]) for r in todos_resultados)
    
    if total == 0:
        asunto = f"📰 Periódicos RD — Sin subastas en Ocoa hoy ({fecha})"
    else:
        asunto = f"🔨 ¡{total} subasta(s) encontrada(s) en Ocoa! — {fecha}"

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
  body {{ font-family: Georgia, serif; background: #f5f0e8; margin: 0; padding: 0; }}
  .wrapper {{ max-width: 700px; margin: 0 auto; padding: 24px; }}
  .header {{ background: #1a1208; color: #f5f0e8; padding: 28px 24px; text-align: center; border-bottom: 4px solid #c8891a; }}
  .header h1 {{ margin: 0; font-size: 26px; letter-spacing: -0.5px; }}
  .header p {{ margin: 8px 0 0; color: #a09080; font-style: italic; font-size: 13px; }}
  .stats {{ display: flex; gap: 12px; margin: 20px 0; }}
  .stat {{ flex: 1; background: white; border: 1px solid #cfc4ae; padding: 16px; text-align: center; }}
  .stat-num {{ font-size: 32px; font-weight: 900; color: #c8891a; font-family: Georgia; line-height: 1; }}
  .stat-label {{ font-size: 11px; color: #7a6e5e; text-transform: uppercase; letter-spacing: 1px; margin-top: 4px; }}
  .section-title {{ font-size: 10px; letter-spacing: 3px; text-transform: uppercase; color: #7a6e5e; margin: 28px 0 12px; border-bottom: 1px solid #cfc4ae; padding-bottom: 8px; }}
  .card {{ background: white; border: 1px solid #cfc4ae; border-top: 4px solid #c8891a; padding: 20px; margin-bottom: 14px; }}
  .card-source {{ font-size: 10px; background: #1a1208; color: #f5f0e8; padding: 2px 8px; display: inline-block; margin-bottom: 8px; }}
  .card-type {{ font-size: 10px; letter-spacing: 2px; text-transform: uppercase; color: #c8891a; font-weight: bold; margin-bottom: 6px; }}
  .card-title {{ font-size: 17px; font-weight: bold; margin-bottom: 8px; color: #1a1208; }}
  .card-body {{ font-size: 13px; line-height: 1.7; color: #3a2e22; }}
  .card-meta {{ margin-top: 12px; padding-top: 10px; border-top: 1px solid #cfc4ae; font-size: 11px; color: #7a6e5e; }}
  .no-results {{ text-align: center; padding: 40px; background: #ede7d6; border: 1px solid #cfc4ae; color: #7a6e5e; font-style: italic; }}
  .footer {{ text-align: center; padding: 20px; font-size: 11px; color: #7a6e5e; border-top: 1px solid #cfc4ae; margin-top: 32px; }}
</style>
</head>
<body>
<div class="wrapper">
  <div class="header">
    <div style="font-size:10px;letter-spacing:4px;color:#c8891a;margin-bottom:6px;">REPÚBLICA DOMINICANA · DETECTOR AUTOMÁTICO</div>
    <h1>Subastas en San José de Ocoa</h1>
    <p>Análisis diario de periódicos nacionales · {fecha}</p>
  </div>

  <div class="stats">
    <div class="stat">
      <div class="stat-num">{total}</div>
      <div class="stat-label">Resultados</div>
    </div>
    <div class="stat">
      <div class="stat-num">{len(todos_resultados)}</div>
      <div class="stat-label">Periódicos</div>
    </div>
    <div class="stat">
      <div class="stat-num">{sum(1 for r in todos_resultados if len(r["resultados"]) > 0)}</div>
      <div class="stat-label">Con hallazgos</div>
    </div>
  </div>
"""

    if total == 0:
        html += """
  <div class="no-results">
    <div style="font-size:40px;margin-bottom:12px;">🔎</div>
    <div style="font-size:18px;font-weight:bold;margin-bottom:6px;">Sin subastas hoy</div>
    <div>No se encontraron avisos de subasta en San José de Ocoa en ningún periódico.</div>
  </div>"""
    else:
        # Ordenar resultados por relevancia
        todos_items = []
        for r in todos_resultados:
            for item in r["resultados"]:
                item["_periodico"] = r["periodico"]
                todos_items.append(item)
        todos_items.sort(key=lambda x: x.get("relevancia", 0), reverse=True)

        html += f'<div class="section-title">🔨 {total} resultado(s) encontrado(s) para: "{busqueda}"</div>'

        for item in todos_items:
            rel = min(5, max(1, int(item.get("relevancia", 3))))
            puntos = "●" * rel + "○" * (5 - rel)
            html += f"""
  <div class="card">
    <span class="card-source">📄 {item.get("_periodico", "")}</span>
    <div class="card-type">{item.get("tipo", "Aviso")}</div>
    <div class="card-title">{item.get("titulo", "Resultado")}</div>
    <div class="card-body">{item.get("descripcion", "").replace(chr(10), "<br>")}</div>
    <div class="card-meta">
      {"📅 <b>Fecha:</b> " + item["fecha"] + " &nbsp;&nbsp;" if item.get("fecha") else ""}
      {"📍 <b>Lugar:</b> " + item["lugar"] + " &nbsp;&nbsp;" if item.get("lugar") else ""}
      {"📞 <b>Contacto:</b> " + item["contacto"] + " &nbsp;&nbsp;" if item.get("contacto") else ""}
      &nbsp;&nbsp; <b>Relevancia:</b> {puntos}
    </div>
  </div>"""

    # Resumen por periódico
    html += '<div class="section-title">📊 Resumen por periódico</div>'
    html += '<table style="width:100%;border-collapse:collapse;font-size:13px;">'
    html += '<tr style="background:#1a1208;color:#f5f0e8;"><th style="padding:8px 12px;text-align:left;">Periódico</th><th style="padding:8px;text-align:center;">Resultados</th></tr>'
    for i, r in enumerate(todos_resultados):
        bg = "white" if i % 2 == 0 else "#f5f0e8"
        count = len(r["resultados"])
        icon = "✅" if count > 0 else "⬜"
        html += f'<tr style="background:{bg};"><td style="padding:8px 12px;">{r["periodico"]}</td><td style="padding:8px;text-align:center;">{icon} {count}</td></tr>'
    html += "</table>"

    html += f"""
  <div class="footer">
    DETECTOR DE SUBASTAS · SAN JOSÉ DE OCOA · Generado automáticamente el {fecha}<br>
    Búsqueda: "{busqueda}"
  </div>
</div>
</body>
</html>"""

    return asunto, html


def enviar_email(asunto: str, html: str) -> bool:
    """Envía el email via Gmail SMTP."""
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = asunto
        msg["From"]    = GMAIL_USER
        msg["To"]      = EMAIL_DESTINO
        msg.attach(MIMEText(html, "html", "utf-8"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASS)
            server.sendmail(GMAIL_USER, EMAIL_DESTINO, msg.as_string())
        print(f"✅ Email enviado a {EMAIL_DESTINO}")
        return True
    except Exception as e:
        print(f"❌ Error enviando email: {e}")
        return False


# ─── MAIN ─────────────────────────────────────────────────────────

def main():
    fecha = datetime.now().strftime("%d/%m/%Y")
    print(f"\n{'='*60}")
    print(f"🔍 Detector de Subastas — {fecha}")
    print(f"   Búsqueda: {BUSQUEDA}")
    print(f"{'='*60}\n")

    todos_resultados = []

    for periodico in PERIODICOS:
        print(f"📰 Raspando {periodico['nombre']}...")
        texto = raspar_periodico(periodico)
        print(f"   → {len(texto)} caracteres extraídos")

        print(f"   → Analizando con Claude...")
        resultado = analizar_con_claude(texto, periodico["nombre"], BUSQUEDA)
        count = len(resultado.get("resultados", []))
        print(f"   → {count} resultado(s) encontrado(s)")

        todos_resultados.append({
            "periodico": periodico["nombre"],
            "resultados": resultado.get("resultados", []),
        })

    total = sum(len(r["resultados"]) for r in todos_resultados)
    print(f"\n{'='*60}")
    print(f"📊 TOTAL: {total} resultado(s) en {len(PERIODICOS)} periódicos")
    print(f"{'='*60}\n")

    asunto, html = construir_email_html(todos_resultados, BUSQUEDA, fecha)
    print(f"📧 Enviando email: {asunto}")
    enviar_email(asunto, html)


if __name__ == "__main__":
    main()
