"""Notifica o dono do projeto via Telegram a cada visita no dashboard.

Roda em background (FastAPI BackgroundTasks) — nunca atrasa o carregamento
da página — e falha em silêncio: um erro na geolocalização ou no Telegram
não pode derrubar o dashboard. Se TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID não
estiverem configurados (config.py), a função só retorna sem fazer nada.
"""
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import config

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"
# ipapi.co tem limite gratuito muito curto (rate-limita rápido em uso real);
# ipwho.is não pede chave e aguenta bem mais volume de graça.
# ip-api.com: grátis, 45 consultas/min, sem chave (só HTTP no plano grátis).
# O ipwho.is, usado antes, esgotou a cota em 20/12/2026 com os avisos de robôs
# e passou a responder "Rate limit exceeded": fica como reserva.
GEOLOCALIZACAO_URL = ("http://ip-api.com/json/{ip}"
                      "?fields=status,city,regionName,country,countryCode,isp,hosting,proxy&lang=pt-BR")
GEOLOCALIZACAO_RESERVA_URL = "https://ipwho.is/{ip}"
_PREFIXOS_LOCAIS = ("127.", "10.", "192.168.", "172.16.", "::1")


def _resolver_ip(ip_forwarded, client_host):
    """ip_forwarded: CF-Connecting-IP (IP real atrás do Cloudflare) ou, sem
    ele, o X-Forwarded-For. request.client.host seria o IP interno do proxy."""
    if ip_forwarded:
        return ip_forwarded.split(",")[0].strip()
    return client_host or "desconhecido"


def _consultar(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=4) as resp:
        return json.load(resp)


def _localizar(ip: str):
    """(texto do local, não avisar). Não avisa IP de datacenter (`hosting`),
    proxy/VPN (`proxy`) ou de fora do Brasil, pelo ip-api; a reserva não traz
    essas marcações, aí é False."""
    if not ip or ip.startswith(_PREFIXOS_LOCAIS) or ip == "desconhecido":
        return "IP local/interno", False
    try:
        d = _consultar(GEOLOCALIZACAO_URL.format(ip=ip))
        if d.get("status") == "success":
            # Fora do Brasil conta como robô: o ip-api não marca vários
            # provedores de proxy (Datacamp/CDN77, DigitalOcean) e em 24/12/2026
            # eram quase todos os avisos; o site é da Grande Vitória.
            datacenter = bool(d.get("hosting") or d.get("proxy")
                              or (d.get("countryCode") and d["countryCode"] != "BR"))
            partes = [p for p in (d.get("city"), d.get("regionName"), d.get("country")) if p]
            if partes:
                local = ", ".join(partes)
                return (f"{local} ({d['isp']})" if d.get("isp") else local), datacenter
            return ip, datacenter
    except Exception:
        pass
    try:
        d = _consultar(GEOLOCALIZACAO_RESERVA_URL.format(ip=ip))
        if d.get("success", True):
            partes = [p for p in (d.get("city"), d.get("region"), d.get("country")) if p]
            if partes:
                return ", ".join(partes), False
    except Exception:
        pass
    return ip, False


def _geolocalizar(ip: str) -> str:
    return _localizar(ip)[0]


# Robôs (buscadores, prévias de link, monitores) abrem centenas de `/?empresa=`
# por hora: em 20/12/2026 eram ~5 avisos por minuto. Não avisam.
_ROBO = re.compile(r"bot|crawl|spider|slurp|preview|fetch|monitor|uptime|kuma|curl|wget|python|"
                   r"httpx|go-http|java|headless|lighthouse|facebookexternalhit|whatsapp|telegram",
                   re.I)
# Mesma pessoa navegando entre empresas: 1 aviso por IP a cada 30 min.
_INTERVALO_VISITA = 30 * 60
_ultima_visita: dict = {}
_trava_visita = threading.Lock()


def _deve_avisar_visita(ip: str, user_agent) -> bool:
    if not user_agent or _ROBO.search(user_agent):
        return False
    agora = time.monotonic()
    with _trava_visita:
        if agora - _ultima_visita.get(ip, -_INTERVALO_VISITA) < _INTERVALO_VISITA:
            return False
        if len(_ultima_visita) > 5000:
            _ultima_visita.clear()
        _ultima_visita[ip] = agora
    return True


def notificar_visita_dashboard(ip_forwarded, client_host, user_agent=None):
    """Dispara a notificação de visita. Chamar via BackgroundTasks."""
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return
    ip = _resolver_ip(ip_forwarded, client_host)
    if not _deve_avisar_visita(ip, user_agent):
        return
    local, datacenter = _localizar(ip)
    if datacenter:
        # Robô com User-Agent de navegador (Amazon, Alibaba, Akamai...): em
        # 20/12/2026 eram 7 de cada 10 avisos que passavam pelo filtro acima.
        return
    agora = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M:%S")
    texto = (
        "🌐 Nova visita no Dashboard de Empresas\n"
        f"📍 {local}\n"
        f"🔢 IP: {ip}\n"
        f"🕒 {agora} (horário de Brasília)"
    )
    body = json.dumps({"chat_id": config.TELEGRAM_CHAT_ID, "text": texto}).encode("utf-8")
    req = urllib.request.Request(
        TELEGRAM_API_URL.format(token=config.TELEGRAM_BOT_TOKEN),
        data=body, headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass


def enviar(texto: str):
    """Envia uma mensagem qualquer (em thread própria: não atrasa a resposta,
    falha em silêncio). Sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID, não faz nada."""
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return
    import threading

    def _go():
        body = json.dumps({"chat_id": config.TELEGRAM_CHAT_ID, "text": texto}).encode("utf-8")
        req = urllib.request.Request(TELEGRAM_API_URL.format(token=config.TELEGRAM_BOT_TOKEN),
                                     data=body, headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=5)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def _agora() -> str:
    return datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M:%S")


def mascarar_email(email: str) -> str:
    """fulano.silva@gmail.com -> fu***@gmail.com (o aviso não precisa do e-mail inteiro)."""
    nome, _, dominio = (email or "").partition("@")
    return (nome[:2] + "***@" + dominio) if dominio else "***"


def notificar_cadastro(email: str, provedor: str, total_contas: int):
    enviar("🆕 Novo cadastro no Empresas GV\n"
           f"👤 {mascarar_email(email)} (via {'Google' if provedor == 'google' else 'link por e-mail'})\n"
           f"📊 Total de contas: {total_contas}\n"
           f"🕒 {_agora()} (horário de Brasília)")


_ACOES_DOACAO = {
    "abriu": "💛 Alguém abriu a tela de doação",
    "copiou_pix": "💸 Alguém COPIOU o Pix copia e cola",
    "sponsors": "🐙 Alguém clicou no GitHub Sponsors",
}


def notificar_doacao(acao: str, ip_forwarded, client_host):
    if acao not in _ACOES_DOACAO:
        return
    local = _geolocalizar(_resolver_ip(ip_forwarded, client_host))
    enviar(f"{_ACOES_DOACAO[acao]}\n📍 {local}\n🕒 {_agora()} (horário de Brasília)\n"
           "(clique não confirma pagamento: confira o extrato do Pix/Sponsors)")
