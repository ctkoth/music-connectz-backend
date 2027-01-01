"""Copy the title and the seller onto every MerchZ purchase made before orders kept their own."""
from django.db import migrations
from django.db.models import OuterRef, Subquery


def fill(apps, schema_editor):
    Item, Purchase = apps.get_model("economy", "MerchItem"), apps.get_model("economy", "MerchPurchase")
    item = Item.objects.filter(pk=OuterRef("item_id"))
    Purchase.objects.filter(item__isnull=False, title="").update(title=Subquery(item.values("title")[:1]), seller_id=Subquery(item.values("seller_id")[:1]))
    Purchase.objects.filter(refunded=True).update(state="refunded")


class Migration(migrations.Migration):
    dependencies = [("economy", "0364_merch_orders")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
