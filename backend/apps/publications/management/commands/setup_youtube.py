from django.core.management.base import BaseCommand, CommandError

from apps.publications.youtube_publisher import (
    authorize_youtube_oauth,
    get_youtube_client_secret_path,
)


class Command(BaseCommand):
    help = 'Conecta sua conta do YouTube (OAuth 2.0) para upload automático de Shorts diários.'

    def handle(self, *args, **options):
        secret_path = get_youtube_client_secret_path()
        if not secret_path.exists():
            raise CommandError(
                f'Arquivo client_secret.json não encontrado em: {secret_path}\n'
                'Baixe a credencial OAuth Desktop no Google Cloud Console (YouTube Data API v3) '
                'e salve como backend/client_secret.json.'
            )

        self.stdout.write('Abrindo o navegador para autorizar sua conta do YouTube...')
        result = authorize_youtube_oauth()
        self.stdout.write(
            self.style.SUCCESS(
                f'YouTube conectado com sucesso! Canal: {result["channel_title"]} ({result["channel_id"]})\n'
                f'Token salvo em: {result["token_path"]}'
            )
        )
