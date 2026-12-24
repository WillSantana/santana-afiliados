"""
Modelo de dados ProductOffer
Especificação V1.0 - Seções 3.6 e 3.7
"""

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from urllib.parse import urlsplit
import re


class CategoryChoices(models.TextChoices):
    OTHER = 'other', 'Outros'
    TECHNOLOGY = 'technology', 'Tecnologia e games'
    FASHION = 'fashion', 'Moda masculina'
    HOME = 'home', 'Casa e utilidades'
    BEAUTY = 'beauty', 'Beleza e cuidados pessoais'


class ProductStatus(models.TextChoices):
    PENDING = 'pending', 'Aguardando aprovação'
    APPROVED = 'approved', 'Aprovado pelo administrador'
    REJECTED = 'rejected', 'Rejeitado pelo administrador'
    PUBLISHED = 'published', 'Publicação realizada'


class ProductOffer(models.Model):
    """
    Entidade central de oportunidade comercial do Santana Afiliados Bot.
    """
    item_id = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        verbose_name="Identificador do anúncio"
    )
    store = models.CharField(
        max_length=32,
        default='mercadolivre',
        db_index=True,
        verbose_name="Loja / Marketplace"
    )
    title = models.CharField(
        max_length=255,
        verbose_name="Nome do produto"
    )
    category = models.CharField(
        max_length=32,
        choices=CategoryChoices.choices,
        default=CategoryChoices.TECHNOLOGY,
        verbose_name="Categoria"
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name="Preço atual"
    )
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Preço original/anterior"
    )
    product_url = models.URLField(
        max_length=1000,
        verbose_name="URL original do produto"
    )
    affiliate_url = models.URLField(
        max_length=1000,
        null=True,
        blank=True,
        verbose_name="URL oficial de afiliado"
    )
    thumbnail = models.URLField(
        max_length=1000,
        null=True,
        blank=True,
        verbose_name="URL da imagem (thumbnail)"
    )
    seller_id = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="Identificador do vendedor"
    )
    seller_reputation = models.CharField(
        max_length=64,
        default='unknown',
        verbose_name="Reputação do vendedor"
    )
    condition = models.CharField(
        max_length=32,
        default='new',
        verbose_name="Condição do produto"
    )
    score = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Pontuação de oportunidade (0-100)"
    )
    classification = models.CharField(
        max_length=64,
        default='pending',
        verbose_name="Classificação comercial"
    )
    status = models.CharField(
        max_length=32,
        choices=ProductStatus.choices,
        default=ProductStatus.PENDING,
        db_index=True,
        verbose_name="Estado do produto"
    )
    
    # Histórico e auditoria
    rejection_reason = models.TextField(
        null=True,
        blank=True,
        verbose_name="Motivo da rejeição"
    )
    approved_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Data de aprovação"
    )
    published_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Data de publicação"
    )
    discovered_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Data de descoberta"
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Última atualização"
    )

    class Meta:
        verbose_name = "Oferta de Produto"
        verbose_name_plural = "Ofertas de Produtos"
        ordering = ['-score', '-discovered_at']

    def __str__(self):
        return f"{self.item_id} - {self.title[:50]} (R$ {self.price})"

    @staticmethod
    def is_valid_listing_permalink(product_url, item_id=None):
        try:
            parsed_url = urlsplit(product_url)
        except ValueError:
            return False

        hostname = (parsed_url.hostname or '').lower()
        if parsed_url.scheme != 'https':
            return False
        if hostname == 'amazon.com.br' or hostname.endswith('.amazon.com.br'):
            return bool(re.search(r'/(?:dp|gp/product|gp/aw/d|d)/[A-Z0-9]{10}(?:[/?#]|$)', parsed_url.path, re.IGNORECASE))
        if hostname == 'shopee.com.br' or hostname.endswith('.shopee.com.br'):
            return bool(
                re.search(r'-i\.\d+\.\d+(?:[/?#]|$)', parsed_url.path, re.IGNORECASE)
                or re.search(r'/(?:product|opaanlp)/\d+/\d+(?:[/?#]|$)', parsed_url.path, re.IGNORECASE)
            )
        if hostname in ('shop.tiktok.com', 'tiktok.com', 'www.tiktok.com', 'm.tiktok.com'):
            return bool(
                re.search(r'/(?:view/product|shop/pdp/[^/?#]+|product)/\d{10,24}(?:[/?#]|$)', parsed_url.path, re.IGNORECASE)
            )
        if hostname in ('aliexpress.com', 'www.aliexpress.com', 'pt.aliexpress.com', 'm.aliexpress.com', 'aliexpress.us', 'www.aliexpress.us') or hostname.endswith('.aliexpress.com') or hostname.endswith('.aliexpress.us'):
            return bool(
                re.search(r'/(?:item|i)/\d{8,20}\.html(?:[/?#]|$)', parsed_url.path, re.IGNORECASE)
            )
        if not (
            hostname == 'mercadolivre.com.br'
            or hostname.endswith('.mercadolivre.com.br')
        ):
            return False
        if hostname.startswith('lista.') or 'as_word' in parsed_url.query.lower():
            return False
        if re.search(r'/jm/search(?:/|$)', parsed_url.path, re.IGNORECASE):
            return False
        return bool(parsed_url.path.strip('/'))

    @property
    def direct_product_url(self):
        return self.product_url

    @property
    def discount_percentage(self):
        """Calcula percentual de desconto se original_price existir e for maior que price."""
        if self.original_price and self.original_price > self.price:
            diff = self.original_price - self.price
            return round((diff / self.original_price) * 100, 1)
        return 0

    @property
    def missing_information(self):
        """Lista campos essenciais ainda pendentes."""
        missing = []
        if not self.affiliate_url:
            missing.append("affiliate_url")
        if self.seller_reputation == "unknown":
            missing.append("seller_reputation")
        return missing

    def calculate_score(self):
        """
        Calcula pontuação de oportunidade de acordo com a Seção 3.3 da especificação:
        - Preço dentro do orçamento (até R$ 200): 20 pts
        - Bônus de ticket de impulso (R$ 30 a R$ 150): +12 pts
        - Reputação do vendedor (verde): 20 pts
        - Produto novo e ativo: 15 pts
        - Competitividade do preço (desconto verificável): até 20 pts
        - Comissão cadastrada e confirmada: 15 pts
        - Atratividade comercial (título, foto, relevância): 10 pts
        Total máx: 100 pts.
        """
        calculated_score = 0

        # 1. Preço dentro do orçamento (até R$ 200 preferencial) + bônus de compra por impulso (R$ 30–R$ 150)
        if self.price <= 200:
            calculated_score += 20
        elif self.price <= 350:
            calculated_score += 10

        if 30 <= self.price <= 150:
            calculated_score += 12

        # 2. Reputação do vendedor
        if self.seller_reputation in ['green', 'platinum', 'gold']:
            calculated_score += 20
        elif self.seller_reputation == 'silver':
            calculated_score += 10

        # 3. Produto novo e ativo
        if self.condition == 'new':
            calculated_score += 15

        # 4. Competitividade do preço (desconto real verificado)
        discount = self.discount_percentage
        if discount >= 20:
            calculated_score += 20
        elif discount >= 10:
            calculated_score += 15
        elif discount > 0:
            calculated_score += 10

        # 5. Comissão cadastrada e confirmada
        if self.affiliate_url:
            calculated_score += 15

        # 6. Atratividade comercial (presença de foto, thumbnail e dados essenciais)
        if self.thumbnail and len(self.title) > 10:
            calculated_score += 10

        # 7. Bônus por categoria de maior comissão média (Beleza 12-16%, Casa/Utilidades 8-12%)
        if self.category == CategoryChoices.BEAUTY:
            calculated_score += 8
        elif self.category == CategoryChoices.HOME:
            calculated_score += 5

        self.score = min(calculated_score, 100)

        # Atualiza a classificação textual conforme faixas da Seção 3.3
        if self.score >= 85:
            self.classification = "excellent"
        elif self.score >= 70:
            self.classification = "good"
        elif self.score >= 50:
            self.classification = "moderate"
        else:
            self.classification = "low"

        return self.score

    def approve(self):
        """Aprova a oferta para preparação de publicação."""
        self.status = ProductStatus.APPROVED
        self.approved_at = timezone.now()
        self.rejection_reason = None
        self.save(update_fields=['status', 'approved_at', 'rejection_reason', 'updated_at'])

    def reject(self, reason=""):
        """Rejeita a oferta pelo administrador."""
        self.status = ProductStatus.REJECTED
        self.rejection_reason = reason
        self.save(update_fields=['status', 'rejection_reason', 'updated_at'])

    def set_affiliate_link(self, affiliate_url):
        """Associa link de afiliado oficial e recalcula a pontuação."""
        self.affiliate_url = affiliate_url
        self.calculate_score()
        self.save(update_fields=['affiliate_url', 'score', 'classification', 'updated_at'])

    def record_price_snapshot(self):
        """
        Registra o preço atual em PriceHistory quando o preço muda ou após 6h sem registro,
        construindo histórico próprio para detectar descontos reais e menor preço histórico.
        """
        if not self.pk or self.price is None:
            return None
        from datetime import timedelta
        last = self.price_history.order_by('-recorded_at', '-id').first()
        now = timezone.now()
        if last and last.price == self.price and (now - last.recorded_at) < timedelta(hours=6):
            return last
        return PriceHistory.objects.create(
            product=self,
            price=self.price,
            original_price=self.original_price,
            recorded_at=now,
        )

    def get_price_history_insight(self, days=30):
        """
        Analisa os últimos N dias de PriceHistory do produto.
        Retorna dict com is_historical_low, min_price, median_price e samples.
        """
        from datetime import timedelta
        cutoff = timezone.now() - timedelta(days=days)
        prices = [
            float(p) for p in self.price_history.filter(recorded_at__gte=cutoff).values_list('price', flat=True)
        ]
        if len(prices) < 2 or self.price is None:
            return {'samples': len(prices), 'is_historical_low': False, 'min_price': None, 'median_price': None}
        prices_sorted = sorted(prices)
        mid = len(prices_sorted) // 2
        median = (
            prices_sorted[mid]
            if len(prices_sorted) % 2 == 1
            else (prices_sorted[mid - 1] + prices_sorted[mid]) / 2.0
        )
        current = float(self.price)
        min_p = prices_sorted[0]
        is_low = current <= min_p and current <= (median * 0.92)
        return {
            'samples': len(prices),
            'is_historical_low': is_low,
            'min_price': round(min_p, 2),
            'median_price': round(median, 2),
        }


class PriceHistory(models.Model):
    """
    Histórico próprio de preços por ProductOffer para validar quedas reais
    e evitar falsos descontos ("metade do dobro").
    """
    product = models.ForeignKey(
        ProductOffer,
        on_delete=models.CASCADE,
        related_name='price_history',
        verbose_name='Produto',
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Preço observado',
    )
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='Preço riscado informado',
    )
    recorded_at = models.DateTimeField(
        default=timezone.now,
        db_index=True,
        verbose_name='Data da leitura',
    )

    class Meta:
        verbose_name = 'Histórico de Preço'
        verbose_name_plural = 'Histórico de Preços'
        ordering = ['-recorded_at', '-id']
        indexes = [
            models.Index(fields=['product', 'recorded_at']),
        ]

    def __str__(self):
        return f'{self.product.item_id} - R$ {self.price} ({self.recorded_at:%d/%m %H:%M})'
