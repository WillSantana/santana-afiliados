"""
Publicador automático de YouTube Shorts via YouTube Data API v3 (OAuth 2.0 oficial).
- Gratuito dentro da cota padrão diária do Google Cloud (10.000 unidades/dia; cada upload = 1.600 -> suporta até 6/dia, padrão 3/dia).
- Lê o manifest diário gerado por `video_generator.py` (`backend/media/videos/AAAA-MM-DD/videos_manifest.json`)
  e sobe apenas os MP4s ainda não enviados (`youtube_video_id` ausente), gravando o ID de volta para evitar duplicidade.
"""

import json
import logging
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

YOUTUBE_SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.readonly',
]


def get_youtube_client_secret_path():
    custom = (getattr(settings, 'YOUTUBE_CLIENT_SECRET_PATH', '') or '').strip()
    if custom:
        return Path(custom)
    return Path(settings.BASE_DIR) / 'client_secret.json'


def get_youtube_token_path():
    custom = (getattr(settings, 'YOUTUBE_TOKEN_PATH', '') or '').strip()
    if custom:
        return Path(custom)
    return Path(settings.BASE_DIR) / '.youtube_token.json'


def has_youtube_credentials():
    return get_youtube_token_path().exists()


def is_youtube_shorts_enabled():
    return bool(getattr(settings, 'YOUTUBE_SHORTS_ENABLED', True)) and has_youtube_credentials()


def _load_youtube_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = get_youtube_token_path()
    if not token_path.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(token_path), YOUTUBE_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding='utf-8')
    if not creds or not creds.valid:
        return None
    return creds


def authorize_youtube_oauth(port=8765):
    """
    Executa o fluxo OAuth Desktop uma única vez, salva `.youtube_token.json`
    e retorna os dados básicos do canal autenticado.
    """
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    secret_path = get_youtube_client_secret_path()
    if not secret_path.exists():
        raise FileNotFoundError(
            f'Arquivo client_secret.json não encontrado em: {secret_path}'
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), YOUTUBE_SCOPES)
    creds = flow.run_local_server(
        port=port,
        prompt='consent',
        authorization_prompt_message='AUTH_URL: {url}',
        success_message='YouTube autorizado com sucesso! Pode fechar esta aba.',
        open_browser=True,
    )

    token_path = get_youtube_token_path()
    token_path.write_text(creds.to_json(), encoding='utf-8')

    youtube = build('youtube', 'v3', credentials=creds)
    resp = youtube.channels().list(part='snippet', mine=True).execute()
    items = resp.get('items') or []
    channel_title = items[0]['snippet']['title'] if items else 'Canal autenticado'
    channel_id = items[0]['id'] if items else ''
    return {
        'channel_id': channel_id,
        'channel_title': channel_title,
        'token_path': str(token_path),
    }


def _build_short_title(item):
    discount = int(item.get('discount_pct') or 0)
    store = (item.get('store') or 'Oferta').strip()
    caption = (item.get('caption') or '').strip()
    first_line = caption.splitlines()[0].strip() if caption else ''
    if first_line:
        base = first_line
    elif discount > 0:
        base = f'🔥 {discount}% OFF na {store}! Achadinho verificado'
    else:
        base = f'🔥 Achadinho verificado na {store}!'

    suffix = ' #Shorts'
    max_base = 100 - len(suffix)
    if '#shorts' in base.lower():
        return base[:100]
    if len(base) > max_base:
        base = base[: max_base - 1].rstrip() + '…'
    return f'{base}{suffix}'


def _build_short_description(item):
    caption = (item.get('caption') or '').strip()
    vitrine_url = (item.get('vitrine_url') or '').strip()
    vip_url = (item.get('vip_url') or '').strip()
    lines = []
    if caption:
        lines.append(caption)
    if vitrine_url and vitrine_url not in caption:
        lines.append(f'🛒 Link da oferta: {vitrine_url}')
    if vip_url and vip_url not in caption:
        lines.append(f'🔥 Grupo VIP grátis: {vip_url}')
    if '#shorts' not in '\n'.join(lines).lower():
        lines.append('#Shorts #Achadinhos #Ofertas #Promocao #GarimpoDeOfertas')
    return '\n\n'.join(lines)[:4900]


def upload_short_video(
    mp4_path,
    title,
    description,
    tags=None,
    privacy_status=None,
):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = _load_youtube_credentials()
    if not creds:
        raise RuntimeError('Credenciais do YouTube ausentes ou expiradas. Rode: python manage.py setup_youtube')

    path = Path(mp4_path)
    if not path.exists():
        raise FileNotFoundError(f'Vídeo MP4 não encontrado: {path}')

    privacy = (
        privacy_status
        or getattr(settings, 'YOUTUBE_SHORTS_PRIVACY', 'public')
        or 'public'
    ).strip().lower()
    if privacy not in ('public', 'unlisted', 'private'):
        privacy = 'public'

    youtube = build('youtube', 'v3', credentials=creds)
    body = {
        'snippet': {
            'title': title[:100],
            'description': description[:4900],
            'tags': tags or ['shorts', 'achadinhos', 'ofertas', 'promocao', 'desconto', 'garimpodeofertas'],
            'categoryId': '22',  # People & Blogs
            'defaultLanguage': 'pt',
        },
        'status': {
            'privacyStatus': privacy,
            'selfDeclaredMadeForKids': False,
        },
    }
    media = MediaFileUpload(str(path), mimetype='video/mp4', resumable=True)
    request = youtube.videos().insert(part='snippet,status', body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response.get('id', '')
    return {
        'video_id': video_id,
        'url': f'https://youtube.com/shorts/{video_id}' if video_id else '',
        'privacy': privacy,
    }


def publish_daily_shorts(date_key=None, limit=None, privacy_status=None):
    """
    Sobe até `limit` vídeos do `videos_manifest.json` do dia que ainda não tenham `youtube_video_id`.
    Atualiza o manifest em disco após cada upload para garantir idempotência.
    """
    if not is_youtube_shorts_enabled():
        return {'uploaded': 0, 'skipped': 0, 'items': [], 'reason': 'not_configured'}

    day = date_key or timezone.localdate().isoformat()
    manifest_path = Path(settings.BASE_DIR) / 'media' / 'videos' / day / 'videos_manifest.json'
    if not manifest_path.exists():
        return {'uploaded': 0, 'skipped': 0, 'items': [], 'reason': 'no_manifest'}

    items = json.loads(manifest_path.read_text(encoding='utf-8'))
    max_uploads = max(1, int(limit or getattr(settings, 'YOUTUBE_SHORTS_DAILY_LIMIT', 3)))

    already_uploaded = sum(1 for item in items if item.get('youtube_video_id'))
    remaining = max(0, max_uploads - already_uploaded)
    if remaining <= 0:
        return {'uploaded': 0, 'skipped': len(items), 'items': [], 'reason': 'daily_limit_reached'}

    uploaded_results = []
    skipped = 0
    for item in items:
        if item.get('youtube_video_id'):
            skipped += 1
            continue
        if len(uploaded_results) >= remaining:
            break
        mp4_path = item.get('mp4_path') or ''
        if not mp4_path or not Path(mp4_path).exists():
            skipped += 1
            continue
        try:
            title = _build_short_title(item)
            description = _build_short_description(item)
            res = upload_short_video(
                mp4_path=mp4_path,
                title=title,
                description=description,
                privacy_status=privacy_status,
            )
            item['youtube_video_id'] = res['video_id']
            item['youtube_url'] = res['url']
            item['youtube_uploaded_at'] = timezone.now().isoformat()
            manifest_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
            uploaded_results.append(res)
        except Exception as exc:
            logger.warning('Falha ao subir Short para YouTube (%s): %s', mp4_path, exc, exc_info=True)
            item['youtube_last_error'] = str(exc)
            manifest_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
            break

    return {
        'uploaded': len(uploaded_results),
        'skipped': skipped,
        'items': uploaded_results,
    }
