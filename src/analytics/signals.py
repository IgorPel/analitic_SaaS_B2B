from django.db.models.signals import pre_save
from django.dispatch import receiver

from analytics.models import PriceHistory, Product


@receiver(pre_save, sender=Product)
def report_uploaded(sender, instance, **kwargs):
    if instance.pk is None:
        return

    try:
        old_instance = Product.objects.get(pk=instance.pk)
    except Product.DoesNotExist:
        return

    PriceHistory.objects.create(
        product=instance,
        price=old_instance.current_price
    )

