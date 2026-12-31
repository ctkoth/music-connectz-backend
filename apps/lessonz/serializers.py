from decimal import Decimal
from rest_framework import serializers

from .models import LessonBooking, LessonOffer


class LessonOfferSerializer(serializers.ModelSerializer):
    teacher_username = serializers.CharField(source="teacher.username", read_only=True)
    distance_km = serializers.FloatField(read_only=True, required=False)

    class Meta:
        model = LessonOffer
        fields = (
            "id", "teacher_username", "persona", "skill", "title", "description",
            "pricing_mode", "price", "currency", "city", "latitude", "longitude",
            "remote_ok", "in_person_ok", "callz_ok", "rating_snapshot", "is_active", "gates",
            "created_at", "distance_km",
            "minutes", "weekly", "tz",
        )
        read_only_fields = ("id", "teacher_username", "rating_snapshot", "created_at", "distance_km",
                            "minutes", "weekly", "tz")

    def validate_title(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Title is required.")
        if len(value) > 140:
            raise serializers.ValidationError("Title must be 140 characters or less.")
        return value

    def validate_latitude(self, value):
        from .views import near
        return near(value)

    validate_longitude = validate_latitude

    def validate_price(self, value):
        if value <= Decimal("0"):
            raise serializers.ValidationError("Price must be greater than $0.")
        return value


class LessonBookingSerializer(serializers.ModelSerializer):
    offer_title = serializers.CharField(source="offer.title", read_only=True)
    teacher_username = serializers.CharField(source="offer.teacher.username", read_only=True)
    student_username = serializers.CharField(source="student.username", read_only=True)

    class Meta:
        model = LessonBooking
        fields = (
            "id", "offer", "offer_title", "teacher_username", "student_username",
            "pricing_mode", "hours", "agreed_total", "currency", "status", "method", "note",
            "created_at",
        )
        read_only_fields = ("id", "agreed_total", "currency", "status", "created_at",
                            "offer_title", "teacher_username", "student_username")
