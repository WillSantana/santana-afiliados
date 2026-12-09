from django.core.management.base import BaseCommand

from apps.publications.video_generator import export_daily_short_videos


class Command(BaseCommand):
    help = 'Gera vídeos curtos verticais (1080x1920 MP4) das Top Ofertas do Dia para TikTok, Reels e Shorts.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=3, help='Quantidade de vídeos curtos para gerar.')

    def handle(self, *args, **options):
        result = export_daily_short_videos(limit=max(1, int(options['limit'])))
        self.stdout.write(
            self.style.SUCCESS(
                f'{result["generated"]} vídeo(s) curto(s) gerado(s) em: {result["output_dir"]}'
            )
        )
        for item in result['items']:
            self.stdout.write(
                f'  - [{item["store"]}] -{item["discount_pct"]}% -> {item["mp4_path"]}'
            )
