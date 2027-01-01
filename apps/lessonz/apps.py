from django.apps import AppConfig


class LessonzConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.lessonz"
    label = "lessonz"
    verbose_name = "LessonZ"

    def ready(self):
        from django.db.models.signals import pre_delete

        from .money import someone_left
        pre_delete.connect(someone_left, sender="lessonz.LessonBooking", dispatch_uid="lessonz-someone-left")
