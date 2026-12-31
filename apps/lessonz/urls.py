from django.urls import path

from .files import PartOpenView, PartsView, PartView
from .posts import PostDetailView, PostListCreateView, PostPublicView, PostUnlockView
from .reviews import ReviewsView
from .views import (
    BookingActionView, BookingListCreateView, EligibilityView, MetaView, OfferDetailView, OfferListCreateView,
    OfferPublicView, ProblemsView,
)

# SkillZ wiring for consistency with other creator apps (defensive).
try:
    from apps.common.training import training_urlpatterns  # noqa
except Exception:  # pragma: no cover
    try:
        from apps.skillz.training import training_urlpatterns  # noqa
    except Exception:  # pragma: no cover
        def training_urlpatterns(app_key):
            return []

urlpatterns = [
    path("meta/", MetaView.as_view(), name="lessonz-meta"),
    path("problems/", ProblemsView.as_view(), name="lessonz-problems"),
    path("reviews/", ReviewsView.as_view(), name="lessonz-reviews"),
    path("posts/<int:pk>/public/", PostPublicView.as_view(), name="lessonz-post-public"),
    path("posts/<int:pk>/parts/", PartsView.as_view(), name="lessonz-parts"),
    path("parts/<int:pk>/", PartView.as_view(), name="lessonz-part"),
    path("parts/open/<str:token>/", PartOpenView.as_view(), name="lessonz-part-open"),
    path("eligibility/", EligibilityView.as_view(), name="lessonz-eligibility"),
    path("offers/", OfferListCreateView.as_view(), name="lessonz-offers"),
    path("offers/<int:pk>/", OfferDetailView.as_view(), name="lessonz-offer-detail"),
    path("offers/<int:pk>/public/", OfferPublicView.as_view(), name="lessonz-offer-public"),
    path("bookings/", BookingListCreateView.as_view(), name="lessonz-bookings"),
    path("bookings/<int:pk>/<str:action>/", BookingActionView.as_view(), name="lessonz-booking-action"),
    path("posts/", PostListCreateView.as_view(), name="lessonz-posts"),
    path("posts/<int:pk>/", PostDetailView.as_view(), name="lessonz-post-detail"),
    path("posts/<int:pk>/unlock/", PostUnlockView.as_view(), name="lessonz-post-unlock"),
] + training_urlpatterns("lessonz")
