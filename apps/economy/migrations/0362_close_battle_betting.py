"""Betting on battles is closed (Corey, January 2027): every open stake goes back to the person who placed it.

Historical models throughout, so this runs the same whatever `models.py` looks like later. A stake's `amount`
moves to `paid_out`, which keeps the record and leaves nothing to pay: the old version is still running while this
migrates, and it would otherwise settle the same stake a second time.
"""
from django.conf import settings
from django.db import migrations
from django.db.models import F


def refund_open_stakes(apps, schema_editor):
    get = lambda name: apps.get_model("economy", name)  # noqa: E731
    Battle, Wager, Wallet = get("Battle"), get("BattleWager"), get("Wallet")
    Transaction, Notification = get("Transaction"), get("Notification")
    # paid_out=0 on a settled battle is somebody who backed the loser: that result stands.
    open_stakes = Wager.objects.select_for_update().filter(amount__gt=0, paid_out=0).exclude(
        battle__status="settled")
    for w in open_stakes:
        battle, amount = Battle.objects.get(pk=w.battle_id), w.amount
        Wallet.objects.get_or_create(user_id=w.user_id)
        Wallet.objects.filter(user_id=w.user_id).update(spinaz=F("spinaz") + amount)
        Wager.objects.filter(pk=w.pk).update(amount=0, paid_out=amount)
        Transaction.objects.create(
            user_id=w.user_id, kind="reward", resource="spinaz", amount=amount, amount_cents=0, dev_tax_cents=0,
            note=f"BattleZ refund: {battle.title}"[:200], app_key="battlez", visibility="restricted")
        Notification.objects.create(
            user_id=w.user_id, kind="system", item_id=f"battle:{battle.pk}",
            text=f"Betting on battles is closed. Your {amount} \U0001f365 on '{battle.title}' is back in your wallet."[:280])
    Battle.objects.exclude(held_wager_spinaz=0).update(held_wager_spinaz=0)


class Migration(migrations.Migration):

    dependencies = [
        ("economy", "0361_ask_watch"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(refund_open_stakes, migrations.RunPython.noop)]
