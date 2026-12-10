from django.core.management.base import BaseCommand

from apps.publications.youtube_publisher import publish_daily_shorts


class Command(BaseCommand):
    help = 'Sobe os vídeos curtos gerados hoje para o YouTube Shorts via API oficial.'

    def add_arguments(self, parser):
        parser.add_argument('--date', type=str, default=None, help='Data no formato AAAA-MM-DD (padrão: hoje).')
        parser.add_argument('--limit', type=int, default=None, help='Limite de vídeos para subir.')
        parser.add_argument('--privacy', type=str, default=None, help='public, unlisted ou private.')

    def handle(self, *args, **options):
        result = publish_daily_shorts(
            date_key=options['date'],
            limit=options['limit'],
            privacy_status=options['privacy'],
        )
        if result.get('reason') == 'not_configured':
            self.stdout.write(
                self.style.WARNING(
                    'YouTube Shorts não conectado ainda. Salve backend/client_secret.json e rode: python manage.py setup_youtube'
                )
            )
            return
        self.stdout.write(
            self.style.SUCCESS(
                f'YouTube Shorts: {result["uploaded"]} enviado(s), {result["skipped"]} pulado(s).'
            )
        )
        for item in result.get('items') or []:
            self.stdout.write(f'  - {item["url"]} ({item["privacy"]})')
