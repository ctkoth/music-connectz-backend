"""Read out the BookZ summaries that are waiting for Corey's own voice. Runs hourly; an hour with none waiting does nothing.

    python manage.py narrate_books                                # on Modal, handing each MP3 to the web service
    python manage.py narrate_books --python PY --models DIR       # with an engine on this machine, kept here: a check
"""
from functools import partial

from django.core.management.base import BaseCommand

from apps.economy import narrator


class Command(BaseCommand):
    help = "Read waiting BookZ summaries out in the platform voice's own recorded voice."

    def add_arguments(self, parser):
        parser.add_argument("--minutes", type=int, default=40, help="Stop after this long, so the next hour starts on time.")
        parser.add_argument("--limit", type=int, default=12)
        parser.add_argument("--python", help="A Python that has the engine installed, to read on this machine.")
        parser.add_argument("--models", help="Where that machine keeps the two models.")

    def handle(self, *args, **o):
        here = {}
        if o["python"]:
            here = {"make": partial(narrator.on_this_machine, python=o["python"], models=o["models"]), "deliver": narrator.keep}
        made, said = narrator.run_due(minutes=o["minutes"], limit=o["limit"], **here)
        self.stdout.write(f"narrate_books: {said}")
