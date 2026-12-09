from django.core.management.base import BaseCommand

from apps.publications.pinterest_publisher import export_daily_social_pins, has_pinterest_api_credentials


class Command(BaseCommand):
    help = 'Gera Pins verticais (1000x1500 Pinterest + 1080x1920 Stories) das melhores ofertas e publica via Pinterest API v5 se configurado.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=6, help='Quantidade de ofertas para gerar criativos.')
        parser.add_argument('--no-stories', action='store_true', help='Gerar apenas Pins 1000x1500 (sem Stories).')
        parser.add_argument('--publish', action='store_true', help='Publicar automaticamente via Pinterest API v5.')

    def handle(self, *args, **options):
        publish_api = bool(options['publish'])
        if publish_api and not has_pinterest_api_credentials():
            self.stdout.write(
                self.style.WARNING(
                    'PINTEREST_ACCESS_TOKEN / PINTEREST_BOARD_ID não configurados no .env; exportando apenas localmente.'
                )
            )
            publish_api = False

        result = export_daily_social_pins(
            limit=max(1, int(options['limit'])),
            include_stories=not options['no_stories'],
            publish_api=publish_api,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f'{result["generated"]} oferta(s) exportada(s) em: {result["output_dir"]}'
            )
        )
        for item in result['items']:
            self.stdout.write(
                f'  - [{item["store"]}] {item["seo_title"]} -> {item["vitrine_url"]}'
            )
