from .owner_moderate import OwnerModerateView
from .owner_charts import SharedChartsView
from .owner_grant import OwnerGrantView
from .owner_purchases import OwnerPurchasesView
from .planupgrade import UpgradeView
from .planz import MembershipRefundView, PlanView
from .spinaz_membership import SpinazMembershipView
from .nexttake import NextTakeView
from .tabopens import TabOpenSummaryView, TabOpenView
from .memberpath import MemberPathView, MemberStepView
from django.urls import path, re_path

from .bodiez_ai_view import BodieZAIDetailView, BodieZAIFormView, BodieZAIReadView, BodieZAIView
from .directz_app import (DirectZCopyrightView, DirectZWorksView,
                          DirectZRateView)
from .media import MediaFileView
from .uploadcheck import UploadCheckView
from .uploadrestore import UploadRestoreView
from .questz import QuestBoardView, QuestClaimView
from .journalz import (JournalDetailView, JournalsView, JournalCostView, JournalEntryView, JournalExportView,
                       JournalLookbackView, JournalShareView, JournalZView)
from .journalz_remind import JournalReminderView
from .journalz_trash import JournalTrashEntryView, JournalTrashView
from .journalz_media import JournalMediaView
from .journalz_insight import JournalOnThisDayView, JournalCalendarView, JournalStatsView, JournalTagsView, JournalWhereView
from .partcredit import PartCreditCrewView, PartCreditDetailView, PartCreditWorkView, PartCreditsView
from .journalz_prompts import JournalPromptsView, JournalTemplateDetailView, JournalTemplatesView
from .embedplays import EmbedPlayView
from .promoz import PromoDeclineView, PromoOpenView, PromoteView
from .budgetz_goals import BudgetGoalsView, BudgetGoalDetailView
from .budgetz_catrules import BudgetCatRulesView, BudgetCatRuleView, BudgetCatRulesApplyView
from .budgetz_split import BudgetSplitView
from .budgetz import (BudgetTrendsView, BudgetBankLinkView, BudgetCompareView, BudgetExportView, BudgetImportView, BudgetBankSessionView, BudgetBankSyncView, BudgetBankUnlinkView,
                      BudgetLimitView, BudgetLineView, BudgetView, EarningsImportView)
from .budgetz_rules import (BudgetAutoView, BudgetPostDueView, BudgetRuleActView, BudgetRuleSkipView,
                            BudgetRuleView, BudgetRulesView)
from .derivedroyalty import DerivedTermsView
from .postdrafts import PostDraftsView, PostDraftView
from .postpoll import PostPollView
from .postz import (MoodCatalogView, PostSaveView, PostBoostView, PostCostView, PostDeleteView, PostOpenView, PostsView,
                    PostJoinView, PostShareView, SubmissionsView, PostProgressionView, DiscoveryFeedView, PostSaleView)
from .publicz import PublicBrowseView, PublicPostView, PublicProfileView
from .gallery import GalleryView
from .genredetect import GenreDetectView
from .aienergy import AiEnergyView
from .skillcredit import WriteSkillsView
from .writecoach import WriteCoachView, WriteScoreView
from .ghostboard import GhostBoardView, GhostRankView
from .characterz import CharacterDetailView, CharactersView
from .mangaz import MangaPageView, MangaPagesView, MangaPanelDrawView
from .statshare import FunnelShareView, ViewShareView
from .links import LinkClickView, LinkTalliesView
from .widgetz import WidgetOpenView, WidgetZView
from .rulez import RulezView
from .classz import ClassZView
from .requirementz import RequirementZView
from .personalityz import PersonalityAxesView, PersonalityTestView
from .religionz import ReligionsView
from .politicz import PoliticsView
from .politicz_quiz import PoliticsQuizView
from .welcome_views import ProfileChecklistView, WelcomeEmailPrefView, WelcomeStopView
from .languagez import LanguagesView
from .trialdoorz import TrialDoorsView
from .trial import TrialPublicStatsView, PublicTiersView
from .retake import RetakeRemindView, RetakeStopView
from .bodiez_trial import BodieZTrialView
from .offerz_engine import (FunnelCatalogView, FunnelOfferRedeemView,
                            FunnelOffersView)
from .lilith_taskz import (LilithBoardView, LilithBudgetView, LilithGoAheadView, LilithMoveView, LilithStarterAddView, LilithTrashView, LilithRoutineDetailView,
                           LilithRoutineListView, LilithSponsorView,
                           LilithTaskCompleteView, LilithTaskDetailView,
                           LilithTaskListView)
from .lilith_checklist import LilithCheckItemView, LilithCheckListView
from .lilith_projects import (LilithAreaDetailView, LilithAreaListView, LilithHeadingDetailView, LilithHeadingListView, LilithProjectDetailView,
                              LilithProjectListView)
from .lilith_logbook import LilithLogbookView, LilithReopenView
from .lilith_tags import LilithTagCreateView, LilithTagDetailView, LilithTagListView
from .karmaz import KarmaRewardsView
from .signbonus import SignBonusView
from .interestz import InterestCatalogView, InterestSaveView, InterestScanView
from .voice import VoiceZView
from .voicez import GuideRewriteView, VoiceDetailView, VoicePreviewView, VoicesView
from .dupez import (DupeZClaimView, DupeZDeleteView, DupeZFlagsView, DupeZVerifyView,
                    DupeZReviewView, DupeZView)
from .callz import CallDetailView, CallRateView, CallsView
from .labelz import (AdvanceLineView, AdvanceView, LabelContractActionView, LabelContractsView, LabelDetailView,
                     LabelListCreateView)
from .sharecard import post_card, profile_card
from .scoreshare import ScoreShareHumanView, ScoreShareMediaView, ScoreShareView, score_card_png
from .coachshare import PostCoachView, post_coach_card
from .weeklybattle import WeeklyBattleView
from .soundz import SoundZView
from .priorities import PrioritiesView
from .coachvoice import CoachVoiceView, CoachSpeakView
from .coach_upgrades import CoachMarketsView
from .dawz import DawZView
from .notes_share import NotePostView, NoteShareView, PublicNoteView
from .worksaves import (WorkLinksView, WorkMetaView, WorkRestoreView, WorkSaveDetailView, WorkSavesView, WorkVersionDetailView, WorkVersionRestoreView,
                        WorkVersionsView)
from .dawsessions import DawSessionAudioView, DawSessionDetailView, DawSessionOpenedView, DawSessionsView
from .attractivenessz_view import AttractivenessZView
from .lookask import LookAskOneView, LookAskView
from .lookshare import LookInviteView, LookShareDetailView, LookSharePostView, LookShareView
from .lookmaxz_view import LookInspireView, LookSampleView, LookmaxZMarketsView, LookmaxZShopView, LookmaxZView
from .soundcloud_engagement import SoundCloudEngagementView
from .appversion import AppVersionView
from .soundcloud_import import SoundCloudImportView
from .soundcloud_library import (ApplyView as SCLibApplyView, DeleteView as SCLibDeleteView,
                                 LibraryView as SCLibView, PreviewView as SCLibPreviewView)
from .coachz import CoachStudioView, RateStudentTakeView, AddStudentView
from .distributez import TranscodeView, LyricsView
from .adz import AdzView, AdDetailView, AdRewardView
from .rewards import (AdmobConfigView, AdmobSsvView, OfferzView,
                      OfferzCallbackView)
from .translate import TranslateView
from .uitext import UiTextView
from .gemini import GeminiImageView
from .notifications import NotificationsView
from .push import PushPrefsView, PushSubscribeView, PushTestView, PushView
from .earn import EarnView
from .battlez import (BattlesView, BattleChallengeView, BattleDetailView, BattlePublicView,
                      BattleEnterView, BattleRespondView, BattleSettleView,
                      BattleWagerView, MoneyBattleVoteView)
from .chatpulse import ChatPulseView
from .unanswered import AnswersView, WaitingForMeView
from .opportunitiez import (
    OpportunitiesPublicView, OpportunitiesView, OpportunitieZMetaView, OpportunitieZView, OpportunityAnswerView, OpportunityPickView,
    OpportunitySaveView, OpportunityView,
)
from .bookz import BookFindView, BookProgressView, BookPublicView, BookSummaryView, BookZView
from .narrator import HouseVoiceView, NarrationFileView, NarrationInView
from .breathz import BreathZView
from .breathz_mine import BreathPatternsView, BreathPatternView, BreathReminderView, BreathTestsView, BreathTestView
from .support import SupportAnswerView, SupportQueueView, SupportReplyView, SupportView
from .healthz import ConditionDetailView, ConditionView, HealthZView, SleepDetailView, SleepView
from .challengez import ChallengeView
from .callouts import ChallengeFilterView, ChallengeInboxView
from .whyz import WhyZView
from .credit_outcomes import CreditOutcomesView
from .sentencez import PunchlineRateView, SentenceInspirationView, SentenceRoyaltyView, SentenceView
from .statz_trial import StatzTrialView
from .superset import BodieZPairView
from .viewz import ViewBeatView, ViewCountsView, ViewMineView, ViewPostResultsView, ViewStartView, ViewTimelineView
from .metricz import HoroscopeView, MetricZView, SubstanceScaleView
from .videoz import VideoDetailView, VideoView
from .videodevelop import VideoDevelopView
from .imagez_cutout import ImageZCutoutView
from .designcoach import DesignCoachView
from .imagez_rate import ImageZRateView
from .sharez import ShareZDetailView, ShareZView
from .tonez import ToneZDetailView, ToneZView
from .lilith_auto import LilithAutoView
from .ladders import LaddersView
from .planmonth import PlanMonthView
from .animez import AnimeConnectZView, AnimePlanView, AnimeRenderView, AnimeWorkView
from .videostitch import VideoStitchDetailView, VideoStitchView
from .instrumentalz import InstrumentalAIPresetView, InstrumentalApplyPresetView, InstrumentalInspirationView, InstrumentalMidiView, InstrumentalMixPresetsView, InstrumentalMixSheetView, InstrumentalMixView, InstrumentalMoodView, InstrumentalView
from .intelligencez import IntelligenceHubView
from .skillzhub import SkillZHubView
from .coachbest import CoachBestView
from .mixz import MixDetailView, MixView
from .mixz_ai import MixAIView
from .mixz_stage import MixStageView
from .panez import PaneZView
from .intelligence_royalty import IntelligenceTargetsView, IntelligenceUseDetailView, IntelligenceUsesView
from .keyconnectz import (KeyboardView, KeySpeakView, KeyTranscribeView,
                          KeyTranslateView)
from .playlistz import (PlaylistCollaboratorsView, PlaylistCopyView, PlaylistDetailView, PlaylistSaveView,
                        PlaylistItemDetailView, PlaylistItemsView,
                        PlaylistReorderView, PlaylistsView,
                        MyAppearancesView, PostPlaylistAppearancesView)
from .moderation import ReportView, BlockView
from .account import AccountExportView, AccountDeleteView
from .chatz import (ChatAnswerView, ChatMessageView, ChatPeopleView, ChatsView, ChatView, MessageSearchView)
from .msgparts import MessageAttachView, MessageFileView
from .messages_view import (MessageDetailView, MessagePinView, MessageReactView, MessageReceiptsView, MessageReportView,
                            MessagesView)
from .logz import FeaturesView, LogZExportView, LogZView
from .observationz import ObservationConsentView, ObservationZView
from .social_verify import SocialReviewQueueView, SocialVerifyView
from .parcel_sequences import (ParcelSequenceDetailView, ParcelSequencePreviewView, ParcelSequencesView,
                               ParcelSequenceStopView)
from .parcel import (ParcelCampaignDetailView, ParcelCampaignView, ParcelClickView, ParcelEmailPrefView,
                     ParcelFollowersView, ParcelGroupDetailView, ParcelGroupView,
                     ParcelExportView, ParcelPreviewView, ParcelReportView, ParcelTemplateView, ParcelUnsubscribeView)
from .reach import ReachGatesView
from .autotopup import AutoTopUpView, AutoTopUpCancelView
from .identity import IdentityView
from .royaltyfactor import RoyaltyRatingsView, SkillzCoachView
from .postparts import PostPartsView
from .collab import (
    CollabAcceptView,
    PostCollabsView,
    CollabDealsView,
    CollabDetailView,
    CollabFundView,
    CollabAdvanceView,
    CollabDeliverView,
    CollabReleaseView,
    CollabDisputeView,
    CollabRefundView,
)
from .merchshop import ShopBuyView, ShopDesignView, ShopView
from .merch import MerchBuyView, MerchDetailView, MerchPublicView, MerchView
from .merch_files import MerchFileView, MerchFilesView, MerchPhotoView, MerchTakeView
from .merch_orders import MerchOrdersView, MerchOrderView, MerchRefundView, MerchSalesView
from .occ import OccChatView
from .occ_taskz import (OccSettingsView, OccSpecView, OccTaskDetailView,
                        OccTaskUndoView, OccTasksView)
from .occ_run import OccRunView
from .occ_more import (GitzView, OccConsoleView, OccEditorView, OccSearchView,
                       TellzView)
from .occ_agent_view import OccAgentView
from .gamez import GameAssetView, GameDetailView, GameFromProjectView, GamezView
from .gamez_build import GameBuildView, GamePlayLinkView, GamePlayTokenView, GamePlayView
from .occ_suggest import OccSuggestView
from .releasez import (CollabDistributeView, PostDistributeView, ReleaseDetailView,
                       ReleaseQueueView, ReleaseSubmitView, ReleasesView)
from .collabspace import (CollabSpaceFilesView, CollabSpaceFileView, CollabSpaceSessionView, CollabSpaceSoundView, CollabSpaceTurnView,
                          CollabSpaceVersionView, CollabSpaceView, SharedTakeView)
from .collab_files import CollabFileDetailView, CollabFilesView
from .venuez import (VenueBookView, VenueBookingCancelView, VenueQuoteView,
                     VenueBookingRespondView, VenueDetailView, VenueListView,
                     VenueRateView)
from .collab_post import CollabNeedsView, CollabPostView
from .payouts import PayoutConnectView, PayoutRefreshView, PayoutsView
from .ai_models import AiModelView
from .badgez import BadgeGiftView, BadgeHoldersView, BadgezView
from .thoroughz import ThoroughZView
from .inventoryz import InventoryAIView, InventoryView
from .superfanz import SuperfanzView
from .bugz import BugTriageView, BugzView
from .logicz import LogicZView
from .skillcredit import TakeSkillsView
from .ratez import DeclaredSkillsView, RateQueueView, RatezView, RatingKindsView
from .occ_workz import (OccWorkDetailView, OccWorkShareView, OccWorkUnshareView,
                        OccWorkzView, PostOccWorkView)
from .payments import (
    CheckoutConfigView,
    FoundingCheckoutView,
    PremiumCheckoutView,
    StatZCheckoutView,
    FoundingClaimView,
    FoundingView,
    PaypalCaptureView,
    PaypalCreateView,
    PaypalWebhookView,
    StripeCheckoutView,
    StripeWebhookView,
)
from .social import (
    MemberProfileView,
    MembersView,
    ProfileView,
    ProfileAvatarView,
    ProfileLocationView,
    ProfileRateView,
    FollowView,
    SocialView,
    AttractivenessRateView,
    AttractivenessView,
    FaceDetailView,
    FaceRateView,
    FaceZView,
)
from .views import (
    AddFundsView,
    AIChargeView,
    LimitsView,
    MembershipView,
    OwnerClaimView,
    OwnerRevenueView,
    PostEmbedsView,
    PromptzBuyView,
    PromptzConvertView,
    RoyaltiesView,
    RoyaltyAccrueView,
    RoyaltyCashoutView,
    SpecZView,
    UploadDetailView,
    UploadsView,
    WalletView,
    PracticeSessionView,
    DrumPatternView,
    DrumPatternDetailView,
    PublicDrumPatternView,
    ToolPreferenceView,
    PatternShareView,
    DrillTakeView,
    CoachObservationsView,
    TakeAnalysisView,
    LeaderboardsView,
    InstrumentLeaderboardView,
)
from .habits import HabitCompleteView, HabitCreateView, HabitListView, HabitScheduleView
from .bodiez_shared import BodieZRoutinePublishView, BodieZSharedCopyView, BodieZSharedRoutinesView
from .bodiez_notes import BodieZCalendarView, BodieZLiftNotesView, BodieZLiftNoteView
from .bodiez_rest import BodieZLiftRestsView, BodieZLiftRestView
from .bodiez_lifts import BodieZLiftProgressView, BodieZLiftsView, BodieZMeasurementDetailView, BodieZMeasurementsView
from .calendarz import CalendarView
from .calendarz_import import CalendarImportView
from .lilith_remind import LilithSnoozeView
from .calendarz_mine import CalendarEventsView, CalendarEventView, CalendarEventSkipView, CalendarExportView
from .inferno import InfernoDeckView, InfernoMatchesView, InfernoStateView, InfernoSwipeView
from .boardz import (BoardListView, BoardPollView, BoardPostView, BoardSearchView, BoardThreadView, BoardView, BoardVoteView)
from .bodiez_float import BodieZFloatStateView, BodieZSessionFloatView
from .bodiez_autotrim import BodieZAutoTrimStateView, BodieZSessionAutoTrimView
from .cleandupes import CleanDupesView
from .dawpro import DawProView
from .healthsync import HealthLinkView, HealthPairView, HealthStateView, HealthStepsView
from .bodiez import (
    BodieZAccessView, BodieZBoardView, BodieZCustomDaysView, BodieZStepsView, BodieZCustomExerciseView, BodieZCustomExerciseDetailView, BodieZPastSessionView, BodieZSessionLogView, BodieZRoutinePlanView, BodieZRoutineThoroughView, BodieZRoutineAddLiftsView, BodieZSessionAddLiftsView, BodieZStepCoachView, BodieZCustomDayDetailView, BodieZBodyMapView, BodieZCoachView, BodieZExerciseHistoryView, BodieZExercisesView,
    BodieZGoalDetailView, BodieZGoalsView, BodieZRecoveryView, BodieZRoutinesView,
    BodieZRoutineDetailView, BodieZRoutineCopyView, BodieZRoutineShareView, BodieZRoutineRedeemView, BodieZSessionRoutineView, BodieZSessionsView, BodieZSessionPingView, BodieZSessionDetailView, BodieZSessionSummaryView, BodieZSessionWriteView, BodieZSessionAICoachView, BodieZSetsView, BodieZSetDetailView, BodieZSetOrderView, BodieZLbFixView,
    BodieZProgressView, BodieZWeightLogView,
)
from .lessonz import (
    CoachProfileView, CoachReviewsView, StudentReviewView, coaches_list_view,
)
from .improvementz import (
    GoalListView, GoalDetailView, DrillPrescriptionListView,
    DrillPrescriptionDetailView, AccountabilityGroupListView,
    AccountabilityGroupDetailView,
)
from .beatz import (
    BeatDetailView, BeatEarningsView, BeatLicensesView, BeatListView, BeatPublicView, BeatPurchaseView, BeatSaveView, BeatUsageReportView,
    ProducerBeatsView,
)
from .beatz_files import BeatFilesView, BeatHearView, BeatTakeView
from .beatz_offers import BeatOfferView, BeatOffersView
from .sonday import SondayBoardViewSet, SondayCardViewSet, SondayMetaView
from .sonday_fields import SondayCommentDetailView, SondayCommentsView, SondayFieldDetailView, SondayFieldsView
from .sonday_auto import SondayAutomationDetailView, SondayAutomationsView
from .sonday_forms import SondayDashboardView, SondayFormDetailView, SondayFormFillView, SondayFormsView

from .skillsplit import CollabSplitView  # noqa: E402

from .energy_buy import EnergyBuyView  # noqa: E402
urlpatterns = [
    path("wallet/", WalletView.as_view(), name="economy-wallet"),
    path("earn/", EarnView.as_view(), name="economy-earn"),
    # OpportunitieZ — what other members are seeking, for collaborators to find.
    path("answers/", AnswersView.as_view(), name="economy-answers"),
    path("answers/next/", WaitingForMeView.as_view(), name="economy-answers-next"),
    path("opportunitiez/", OpportunitieZView.as_view(), name="economy-opportunitiez"),
    path("opportunitiez/meta/", OpportunitieZMetaView.as_view(), name="economy-opportunitiez-meta"),
    path("opportunitiez/public/", OpportunitiesPublicView.as_view(), name="economy-opportunitiez-public"),
    path("opportunitiez/open/", OpportunitiesView.as_view(), name="economy-opportunitiez-open"),
    path("opportunitiez/open/<int:pk>/", OpportunityView.as_view(), name="economy-opportunitiez-one"),
    path("opportunitiez/open/<int:pk>/answer/", OpportunityAnswerView.as_view(), name="economy-opportunitiez-answer"),
    path("opportunitiez/open/<int:pk>/save/", OpportunitySaveView.as_view(), name="economy-opportunitiez-save"),
    path("opportunitiez/open/<int:pk>/people/<int:answer_id>/", OpportunityPickView.as_view(), name="economy-opportunitiez-pick"),
    # BattleZ — a challenge, gated by the same five ranges as everything else.
    path("battlez/weekly/", WeeklyBattleView.as_view(), name="economy-battlez-weekly"),
    path("battlez/", BattlesView.as_view(), name="economy-battlez"),
    path("battlez/challenge/", BattleChallengeView.as_view(), name="economy-battle-challenge"),
    path("battlez/challengez/", ChallengeInboxView.as_view(), name="economy-challengez"),
    path("battlez/challengez/filters/", ChallengeFilterView.as_view(), name="economy-challengez-filters"),
    path("battlez/moneyvote/", MoneyBattleVoteView.as_view(), name="economy-battle-moneyvote"),
    path("battlez/<int:pk>/", BattleDetailView.as_view(), name="economy-battle"),
    path("battlez/<int:pk>/public/", BattlePublicView.as_view(), name="economy-battle-public"),
    path("battlez/<int:pk>/respond/", BattleRespondView.as_view(), name="economy-battle-respond"),
    path("battlez/<int:pk>/wager/", BattleWagerView.as_view(), name="economy-battle-wager"),
    path("battlez/<int:pk>/settle/", BattleSettleView.as_view(), name="economy-battle-settle"),
    path("battlez/<int:pk>/enter/", BattleEnterView.as_view(), name="economy-battle-enter"),
    # KeyConnectZ — the keyboard. Wallpaper is Premium; translate is free.
    path("sentencez/", SentenceView.as_view(), name="economy-sentencez"),
    path("creditz/", CreditOutcomesView.as_view(), name="economy-creditz"),
    path("energy/buy/", EnergyBuyView.as_view(), name="economy-energy-buy"),
    path("bookz/", BookZView.as_view(), name="economy-bookz"),
    path("bookz/public/", BookPublicView.as_view(), name="economy-bookz-public"),
    path("bookz/find/", BookFindView.as_view(), name="economy-bookz-find"),
    path("bookz/summary/", BookSummaryView.as_view(), name="economy-bookz-summary"),
    path("bookz/progress/", BookProgressView.as_view(), name="economy-bookz-progress"),
    path("bookz/voice/", HouseVoiceView.as_view(), name="economy-bookz-voice"),
    path("bookz/narration/", NarrationInView.as_view(), name="economy-bookz-narration-in"),
    # The filename last and no trailing slash, like every other media address here.
    re_path(r"^bookz/narration/(?P<pk>\d+)/(?P<filename>[^/]+)$", NarrationFileView.as_view(), name="economy-bookz-narration-file"),
    path("breathz/", BreathZView.as_view(), name="economy-breathz"),
    path("breathz/patterns/", BreathPatternsView.as_view(), name="economy-breathz-patterns"),
    path("breathz/patterns/<int:pk>/", BreathPatternView.as_view(), name="economy-breathz-pattern"),
    path("breathz/tests/", BreathTestsView.as_view(), name="economy-breathz-tests"),
    path("breathz/tests/<int:pk>/", BreathTestView.as_view(), name="economy-breathz-test"),
    path("breathz/reminder/", BreathReminderView.as_view(), name="economy-breathz-reminder"),
    path("support/", SupportView.as_view(), name="economy-support"),
    path("support/queue/", SupportQueueView.as_view(), name="economy-support-queue"),
    path("support/<int:pk>/reply/", SupportReplyView.as_view(), name="economy-support-reply"),
    path("support/<int:pk>/answer/", SupportAnswerView.as_view(), name="economy-support-answer"),
    path("healthz/", HealthZView.as_view(), name="economy-healthz"),
    path("healthz/sleep/", SleepView.as_view(), name="economy-healthz-sleep"),
    path("healthz/sleep/<int:pk>/", SleepDetailView.as_view(), name="economy-healthz-sleep-detail"),
    path("healthz/conditions/", ConditionView.as_view(), name="economy-healthz-conditions"),
    path("healthz/conditions/<int:pk>/", ConditionDetailView.as_view(), name="economy-healthz-conditions-detail"),
    path("whyz/", WhyZView.as_view(), name="economy-whyz"),
    path("challenge/<str:app_key>/", ChallengeView.as_view(), name="economy-challenge"),
    path("statz-trial/", StatzTrialView.as_view(), name="economy-statz-trial"),
    path("views/start/", ViewStartView.as_view(), name="economy-views-start"),
    path("views/beat/", ViewBeatView.as_view(), name="economy-views-beat"),
    path("views/counts/", ViewCountsView.as_view(), name="economy-views-counts"),
    path("views/timeline/", ViewTimelineView.as_view(), name="economy-views-timeline"),
    path("views/mine/", ViewMineView.as_view(), name="economy-views-mine"),
    path("views/post/<int:pk>/", ViewPostResultsView.as_view(), name="economy-views-post"),
    path("videoz/", VideoView.as_view(), name="economy-videoz"),
    path("videoz/<int:pk>/", VideoDetailView.as_view(), name="economy-videoz-detail"),
    path("videoz/develop/", VideoDevelopView.as_view(), name="economy-videoz-develop"),
    path("imagez/cutout/", ImageZCutoutView.as_view(), name="economy-imagez-cutout"),
    path("designcoach/", DesignCoachView.as_view(), name="economy-designcoach"),
    path("imagez/rate/", ImageZRateView.as_view(), name="economy-imagez-rate"),
    path("ladders/", LaddersView.as_view(), name="economy-ladders"),
    path("planmonth/", PlanMonthView.as_view(), name="economy-plan-month"),
    path("tonez/", ToneZView.as_view(), name="economy-tonez"),
    path("tonez/<int:pk>/", ToneZDetailView.as_view(), name="economy-tonez-detail"),
    path("sharez/", ShareZView.as_view(), name="economy-sharez"),
    path("sharez/<str:token>/", ShareZDetailView.as_view(), name="economy-sharez-detail"),
    path("videoz/stitch/", VideoStitchView.as_view(), name="economy-videoz-stitch"),
    path("videoz/stitch/<int:pk>/", VideoStitchDetailView.as_view(), name="economy-videoz-stitch-detail"),
    path("substancez/", SubstanceScaleView.as_view(), name="economy-substancez-scale"),
    path("metricz/<str:kind>/", MetricZView.as_view(), name="economy-metricz"),
    path("horoscope/<str:sign>/", HoroscopeView.as_view(), name="economy-horoscope"),
    path("instrumentalz/", InstrumentalView.as_view(), name="economy-instrumentalz"),
    path("instrumentalz/inspiration/", InstrumentalInspirationView.as_view(), name="economy-instrumentalz-inspiration"),
    path("instrumentalz/moods/", InstrumentalMoodView.as_view(), name="economy-instrumentalz-moods"),
    path("instrumentalz/<int:pk>/midi/", InstrumentalMidiView.as_view(), name="economy-instrumentalz-midi"),
    path("instrumentalz/mixpresets/", InstrumentalMixPresetsView.as_view(), name="economy-instrumentalz-mixpresets"),
    path("instrumentalz/mixpresets/ai/", InstrumentalAIPresetView.as_view(), name="economy-instrumentalz-aipreset"),
    path("instrumentalz/<int:pk>/preset/", InstrumentalApplyPresetView.as_view(), name="economy-instrumentalz-preset"),
    path("instrumentalz/<int:pk>/mix/", InstrumentalMixView.as_view(), name="economy-instrumentalz-mix"),
    path("instrumentalz/<int:pk>/mixsheet/", InstrumentalMixSheetView.as_view(), name="economy-instrumentalz-mixsheet"),
    # Mix ConnectZ — mastering that runs on the member's device; this keeps the
    # ladder and the masters they chose to save. The hub is IntelligenceZ's front
    # door: every app in it, its price before it is opened, and recent pieces.
    path("mixz/", MixView.as_view(), name="economy-mixz"),
    path("mixz/<int:pk>/", MixDetailView.as_view(), name="economy-mixz-detail"),
    path("mixz/ai/", MixAIView.as_view(), name="economy-mixz-ai"),
    path("mixz/stage/", MixStageView.as_view(), name="economy-mixz-stage"),
    path("panez/", PaneZView.as_view(), name="economy-panez"),
    path("intelligencez/", IntelligenceHubView.as_view(), name="economy-intelligencez"),
    # SkillZ — the front door of the seven instrument coaches (and the Home of the
    # standalone SkillZ app): the price of a take before any coach is opened.
    path("skillz/", SkillZHubView.as_view(), name="economy-skillz"),
    path("coachbest/<str:username>/<str:app_key>/", CoachBestView.as_view(), name="economy-coachbest"),
    path("intelligence/targets/", IntelligenceTargetsView.as_view(), name="economy-intelligence-targets"),
    path("intelligence/uses/", IntelligenceUsesView.as_view(), name="economy-intelligence-uses"),
    path("intelligence/uses/<int:pk>/", IntelligenceUseDetailView.as_view(), name="economy-intelligence-use"),
    path("sentencez/inspiration/", SentenceInspirationView.as_view(), name="economy-sentencez-inspiration"),
    path("sentencez/<int:pk>/royalty/", SentenceRoyaltyView.as_view(), name="economy-sentencez-royalty"),
    path("sentencez/<int:pk>/punchline/<int:idx>/rate/", PunchlineRateView.as_view(), name="economy-sentencez-punchline-rate"),
    # What genre an attached clip is, for the pickers in PostZ and the coach.
    path("genredetect/", GenreDetectView.as_view(), name="economy-genredetect"),
    path("keyz/", KeyboardView.as_view(), name="economy-keyz"),
    path("keyz/translate/", KeyTranslateView.as_view(), name="economy-keyz-translate"),
    # Voice, both directions. Neither is gated by tier — the allowance is, and
    # GET keyz/ publishes it before either button is pressed.
    path("keyz/transcribe/", KeyTranscribeView.as_view(), name="economy-keyz-transcribe"),
    path("keyz/speak/", KeySpeakView.as_view(), name="economy-keyz-speak"),
    path("wallet/add/", AddFundsView.as_view(), name="economy-wallet-add"),
    path("owner/moderate/", OwnerModerateView.as_view(), name="economy-owner-moderate"),
    path("owner/grant/", OwnerGrantView.as_view(), name="economy-owner-grant"),
    path("owner/revenue/", OwnerRevenueView.as_view(), name="economy-owner-revenue"),
    path("membership/", MembershipView.as_view(), name="economy-membership"),
    path("membership/spinaz/", SpinazMembershipView.as_view(), name="economy-membership-spinaz"),
    path("membership/upgrade/", UpgradeView.as_view(), name="economy-membership-upgrade"),
    path("membership/plan/", PlanView.as_view(), name="economy-membership-plan"),
    path("membership/refund/", MembershipRefundView.as_view(), name="economy-membership-refund"),
    path("owner/claim/", OwnerClaimView.as_view(), name="economy-owner-claim"),
    path("limits/", LimitsView.as_view(), name="economy-limits"),
    path("ai/charge/", AIChargeView.as_view(), name="economy-ai-charge"),
    path("promptz/buy/", PromptzBuyView.as_view(), name="economy-promptz-buy"),
    path("promptz/convert/", PromptzConvertView.as_view(), name="economy-promptz-convert"),
    path("ai/occ/", OccChatView.as_view(), name="economy-ai-occ"),
    # OCC — Ocular Code ConnectZ.
    path("occ/spec/", OccSpecView.as_view(), name="economy-occ-spec"),
    path("occ/settings/", OccSettingsView.as_view(), name="economy-occ-settings"),
    path("occ/taskz/", OccTasksView.as_view(), name="economy-occ-taskz"),
    path("occ/taskz/<int:pk>/", OccTaskDetailView.as_view(), name="economy-occ-task"),
    path("occ/taskz/<int:pk>/undo/", OccTaskUndoView.as_view(), name="economy-occ-task-undo"),
    # WorkZ — what went into OCC, what came out, and where it goes next.
    # The sandbox. Off, and saying why, until the Modal tokens are set.
    path("occ/files/", OccEditorView.as_view(), name="economy-occ-files"),
    path("occ/console/", OccConsoleView.as_view(), name="economy-occ-console"),
    path("occ/search/", OccSearchView.as_view(), name="economy-occ-search"),
    path("occ/tellz/", TellzView.as_view(), name="economy-occ-tellz"),
    path("occ/gitz/", GitzView.as_view(), name="economy-occ-gitz"),
    path("occ/run/", OccRunView.as_view(), name="economy-occ-run"),
    # The agent loop — OCC reading and changing a project, not describing it.
    # GET states the ceiling before POST spends anything.
    path("occ/agent/", OccAgentView.as_view(), name="economy-occ-agent"),
    # GameZ — the tab occ_spec has advertised, and EXPORT_ROUTES has pointed
    # at, since before anything served either.
    path("gamez/", GamezView.as_view(), name="economy-gamez"),
    # OCC project -> GameZ game. GET states what it will hold; POST makes it (once per project).
    path("gamez/from-project/", GameFromProjectView.as_view(), name="economy-gamez-from-project"),
    path("gamez/<int:pk>/", GameDetailView.as_view(), name="economy-game"),
    path("gamez/<int:pk>/assets/", GameAssetView.as_view(), name="economy-game-assets"),
    path("gamez/<int:pk>/build/", GameBuildView.as_view(), name="economy-game-build"),
    # The bundle. Every response carries a CSP sandbox — see gamez_build.py.
    # A frame cannot send the login header, so it opens a link from play-link/.
    # The token routes come BEFORE the bearer routes below, or "play/t/<token>/"
    # would be read as a file path under the owner's login.
    path("gamez/<int:pk>/play-link/", GamePlayLinkView.as_view(), name="economy-game-play-link"),
    path("gamez/<int:pk>/play/t/<str:token>/", GamePlayTokenView.as_view(),
         name="economy-game-play-token"),
    path("gamez/<int:pk>/play/t/<str:token>/<path:path>", GamePlayTokenView.as_view(),
         name="economy-game-play-token-file"),
    path("gamez/<int:pk>/play/", GamePlayView.as_view(), name="economy-game-play"),
    path("gamez/<int:pk>/play/<path:path>", GamePlayView.as_view(),
         name="economy-game-play-file"),
    # SuggestionZ proposes and waits; AutomationZ drops the tap on what's safe.
    path("occ/suggest/", OccSuggestView.as_view(), name="economy-occ-suggest"),
    path("occ/workz/", OccWorkzView.as_view(), name="economy-occ-workz"),
    path("occ/workz/<int:pk>/", OccWorkDetailView.as_view(), name="economy-occ-work"),
    path("occ/workz/<int:pk>/share/", OccWorkShareView.as_view(), name="economy-occ-work-share"),
    path("occ/workz/<int:pk>/unshare/", OccWorkUnshareView.as_view(), name="economy-occ-work-unshare"),
    path("translate/", TranslateView.as_view(), name="economy-translate"),
    # The app's own screens in the member's language: shared, free to the member.
    path("uitext/", UiTextView.as_view(), name="economy-uitext"),
    path("gemini/image/", GeminiImageView.as_view(), name="economy-gemini-image"),
    # CallZ. The rate route is separate and comes FIRST in the flow: a member
    # asks what a call costs before anything rings, which is the whole
    # cost/gain rule for a feature priced by the minute.
    path("callz/rate/<str:username>/", CallRateView.as_view(), name="economy-callz-rate"),
    path("callz/", CallsView.as_view(), name="economy-callz"),
    path("callz/<int:pk>/", CallDetailView.as_view(), name="economy-call"),
    path("callz/<int:pk>/<str:action>/", CallDetailView.as_view(), name="economy-call-action"),
    # Link previews. These are NOT under /api/ on purpose — they are the same
    # addresses a person shares, served as HTML to whatever cannot run
    # JavaScript. See sharecard.py and the vercel.json note in the PR.
    path("share/u/<str:username>", profile_card, name="share-profile"),
    path("share/p/<int:pk>", post_card, name="share-post"),
    # Shareable score cards: JSON for the page + a 1200x630 image for crawlers.
    path("scores/<str:token>/", ScoreShareView.as_view(), name="score-share"),
    path("scores/<str:token>/card.png", score_card_png, name="score-share-card"),
    path("scores/<str:token>/human/", ScoreShareHumanView.as_view(), name="score-share-human"),
    path("scores/<str:token>/media/", ScoreShareMediaView.as_view(), name="score-share-media"),
    # The coach's read posted WITH a song, and who may see it (coachshare.py).
    # `posts/<id>/coach/` is the same view under the name the screens were
    # briefed with; `postz/` is where every other PostZ route lives.
    path("postz/<int:pk>/coach/", PostCoachView.as_view(), name="economy-postz-coach"),
    path("postz/<int:pk>/boost/", PostBoostView.as_view(), name="economy-postz-boost"),
    path("posts/<int:pk>/coach/", PostCoachView.as_view(), name="economy-posts-coach"),
    path("postz/<int:pk>/coach-card.png", post_coach_card, name="economy-postz-coach-card"),
    path("soundz/", SoundZView.as_view(), name="economy-soundz"),
    path("coach/markets/", CoachMarketsView.as_view(), name="economy-coach-markets"),
    path("coachvoice/", CoachVoiceView.as_view(), name="economy-coachvoice"),
    path("coachvoice/speak/", CoachSpeakView.as_view(), name="economy-coachvoice-speak"),
    path("dawz/", DawZView.as_view(), name="economy-dawz"),
    path("dawz/sessions/", DawSessionsView.as_view(), name="economy-daw-sessions"),
    path("dawz/sessions/<str:sid>/audio/<str:src>/", DawSessionAudioView.as_view(), name="economy-daw-session-audio"),
    path("dawz/sessions/<str:sid>/opened/", DawSessionOpenedView.as_view(), name="economy-daw-session-opened"),
    path("dawz/sessions/<str:sid>/", DawSessionDetailView.as_view(), name="economy-daw-session"),
    path("works/", WorkSavesView.as_view(), name="economy-works"),
    path("works/<str:app>/<str:wid>/", WorkSaveDetailView.as_view(), name="economy-work"),
    path("works/<str:app>/<str:wid>/share/", NoteShareView.as_view(), name="economy-note-share"),
    path("works/<str:app>/<str:wid>/post/", NotePostView.as_view(), name="economy-note-post"),
    path("notes/s/<str:token>/", PublicNoteView.as_view(), name="economy-note-public"),
    path("works/<str:app>/<str:wid>/links/", WorkLinksView.as_view(), name="economy-work-links"),
    path("works/<str:app>/<str:wid>/meta/", WorkMetaView.as_view(), name="economy-work-meta"),
    path("works/<str:app>/<str:wid>/restore/", WorkRestoreView.as_view(), name="economy-work-restore"),
    path("works/<str:app>/<str:wid>/versions/", WorkVersionsView.as_view(), name="economy-work-versions"),
    path("works/<str:app>/<str:wid>/versions/<int:vid>/", WorkVersionDetailView.as_view(), name="economy-work-version"),
    path("works/<str:app>/<str:wid>/versions/<int:vid>/restore/", WorkVersionRestoreView.as_view(), name="economy-work-version-restore"),
    path("attractivenessz/", AttractivenessZView.as_view(), name="economy-attractivenessz"),
    path("lookmaxz/", LookmaxZView.as_view(), name="economy-lookmaxz"),
    path("lookmaxz/sample/", LookSampleView.as_view(), name="economy-lookmaxz-sample"),
    path("lookmaxz/shop/", LookmaxZShopView.as_view(), name="economy-lookmaxz-shop"),
    path("lookmaxz/inspire/", LookInspireView.as_view(), name="economy-lookmaxz-inspire"),
    path("lookmaxz/markets/", LookmaxZMarketsView.as_view(), name="economy-lookmaxz-markets"),
    path("lookmaxz/share/", LookShareView.as_view(), name="economy-lookmaxz-share"),
    path("lookmaxz/share/<str:token>/", LookShareDetailView.as_view(), name="economy-lookmaxz-share-one"),
    path("lookmaxz/share/<str:token>/post/", LookSharePostView.as_view(), name="economy-lookmaxz-share-post"),
    path("lookmaxz/ask/", LookAskView.as_view(), name="economy-lookmaxz-ask"),
    path("lookmaxz/ask/<int:pk>/", LookAskOneView.as_view(), name="economy-lookmaxz-ask-one"),
    path("lookmaxz/invite/<str:handle>/", LookInviteView.as_view(), name="economy-lookmaxz-invite"),
    path("soundcloud/engagement/", SoundCloudEngagementView.as_view(), name="economy-soundcloud-engagement"),
    path("soundcloud/import/", SoundCloudImportView.as_view(), name="economy-soundcloud-import"),
    path("soundcloud/library/", SCLibView.as_view(), name="economy-soundcloud-library"),
    path("soundcloud/library/preview/", SCLibPreviewView.as_view(), name="economy-soundcloud-library-preview"),
    path("soundcloud/library/apply/", SCLibApplyView.as_view(), name="economy-soundcloud-library-apply"),
    path("soundcloud/library/delete/", SCLibDeleteView.as_view(), name="economy-soundcloud-library-delete"),
    path("coachz/studio/", CoachStudioView.as_view(), name="economy-coachz-studio"),
    path("coachz/rate/", RateStudentTakeView.as_view(), name="economy-coachz-rate"),
    path("coachz/add-student/", AddStudentView.as_view(), name="economy-coachz-add-student"),
    path("specz/", SpecZView.as_view(), name="economy-specz"),
    path("specz/buy/", SpecZView.as_view(), name="economy-specz-buy"),
    # Removing one is a DELETE on the thing itself, not a POST to /remove/.
    path("specz/<int:pk>/", SpecZView.as_view(), name="economy-specz-item"),
    path("royalties/", RoyaltiesView.as_view(), name="economy-royalties"),
    path("royalties/accrue/", RoyaltyAccrueView.as_view(), name="economy-royalties-accrue"),
    path("royalties/cashout/", RoyaltyCashoutView.as_view(), name="economy-royalties-cashout"),
    # Taking it OUT — the only path where money leaves the platform.
    path("payouts/", PayoutsView.as_view(), name="economy-payouts"),
    path("payouts/connect/", PayoutConnectView.as_view(), name="economy-payouts-connect"),
    path("payouts/refresh/", PayoutRefreshView.as_view(), name="economy-payouts-refresh"),
    path("uploads/", UploadsView.as_view(), name="economy-uploads"),
    path("uploads/check/", UploadCheckView.as_view(), name="economy-uploads-check"),
    path("uploads/<int:pk>/", UploadDetailView.as_view(), name="economy-upload-detail"),
    path("uploads/<int:pk>/restore/", UploadRestoreView.as_view(), name="economy-upload-restore"),
    # The address an upload is HANDED OUT under, and the only one anything
    # stores. Resolved to wherever the bytes are on every request, so a signed
    # bucket URL is minted fresh instead of being frozen into a post that then
    # goes dead an hour later. No trailing slash, and the filename last —
    # `upload_behind()` finds the take on a post by the tail of its URL.
    re_path(r"^media/(?P<pk>\d+)/(?P<filename>[^/]+)$",
            MediaFileView.as_view(), name="economy-media-file"),
    path("checkout/config/", CheckoutConfigView.as_view(), name="economy-checkout-config"),
    path("checkout/stripe/", StripeCheckoutView.as_view(), name="economy-checkout-stripe"),
    path("checkout/paypal/", PaypalCreateView.as_view(), name="economy-checkout-paypal"),
    path("checkout/paypal/capture/", PaypalCaptureView.as_view(), name="economy-checkout-paypal-capture"),
    path("webhooks/stripe/", StripeWebhookView.as_view(), name="economy-webhook-stripe"),
    path("webhooks/paypal/", PaypalWebhookView.as_view(), name="economy-webhook-paypal"),
    path("founding/", FoundingView.as_view(), name="economy-founding"),
    path("founding/claim/", FoundingClaimView.as_view(), name="economy-founding-claim"),
    path("founding/checkout/", FoundingCheckoutView.as_view(), name="economy-founding-checkout"),
    path("premium/checkout/", PremiumCheckoutView.as_view(), name="economy-premium-checkout"),
    path("statz/checkout/", StatZCheckoutView.as_view(), name="economy-statz-checkout"),
    path("attractiveness/", AttractivenessView.as_view(), name="economy-attractiveness"),
    path("attractiveness/rate/", AttractivenessRateView.as_view(), name="economy-attractiveness-rate"),
    path("facez/", FaceZView.as_view(), name="economy-facez"),
    path("facez/<int:pk>/", FaceDetailView.as_view(), name="economy-face-detail"),
    path("facez/<int:pk>/rate/", FaceRateView.as_view(), name="economy-face-rate"),
    path("profile/", ProfileView.as_view(), name="economy-profile"),
    path("profile/avatar/", ProfileAvatarView.as_view(), name="economy-profile-avatar"),
    path("profile/rate/", ProfileRateView.as_view(), name="economy-profile-rate"),
    path("profile/location/", ProfileLocationView.as_view(), name="economy-profile-location"),
    path("follow/", FollowView.as_view(), name="economy-follow"),
    path("notifications/", NotificationsView.as_view(), name="economy-notifications"),
    path("push/", PushView.as_view(), name="economy-push"),
    path("push/subscribe/", PushSubscribeView.as_view(), name="economy-push-subscribe"),
    path("push/prefs/", PushPrefsView.as_view(), name="economy-push-prefs"),
    path("push/test/", PushTestView.as_view(), name="economy-push-test"),
    path("messages/", MessagesView.as_view(), name="economy-messages"),
    path("messages/pulse/", ChatPulseView.as_view(), name="economy-messages-pulse"),
    path("messages/attach/", MessageAttachView.as_view(), name="economy-messages-attach"),
    path("messages/receipts/", MessageReceiptsView.as_view(), name="economy-messages-receipts"),
    path("messages/search/", MessageSearchView.as_view(), name="economy-messages-search"),
    path("messages/file/<str:token>/", MessageFileView.as_view(), name="economy-message-file"),
    path("messages/chats/", ChatsView.as_view(), name="economy-chats"),
    path("messages/chats/<int:pk>/", ChatView.as_view(), name="economy-chat"),
    path("messages/chats/<int:pk>/answer/", ChatAnswerView.as_view(), name="economy-chat-answer"),
    path("messages/chats/<int:pk>/people/", ChatPeopleView.as_view(), name="economy-chat-people"),
    path("messages/chats/<int:pk>/m/<int:mid>/", ChatMessageView.as_view(), name="economy-chat-message"),
    path("messages/<int:pk>/", MessageDetailView.as_view(), name="economy-message"),
    path("messages/<int:pk>/react/", MessageReactView.as_view(), name="economy-message-react"),
    path("messages/<int:pk>/pin/", MessagePinView.as_view(), name="economy-message-pin"),
    path("messages/<int:pk>/report/", MessageReportView.as_view(), name="economy-message-report"),
    path("habits/", HabitCreateView.as_view(), name="economy-habits"),
    path("habits/list/", HabitListView.as_view(), name="economy-habits-list"),
    path("habits/<int:habit_id>/schedule/", HabitScheduleView.as_view(), name="economy-habit-schedule"),
    path("habits/<int:habit_id>/complete/", HabitCompleteView.as_view(), name="economy-habit-complete"),
    path("logz/", LogZView.as_view(), name="economy-logz"),
    # A ledger you can read and not act on is the read-only surface the
    # cross-pollination rule calls unfinished. This is the acting-on.
    path("logz/export/", LogZExportView.as_view(), name="economy-logz-export"),
    path("features/", FeaturesView.as_view(), name="economy-features"),
    path("observationz/", ObservationZView.as_view(), name="economy-observationz"),
    path("observationz/consent/", ObservationConsentView.as_view(), name="economy-observationz-consent"),
    path("report/", ReportView.as_view(), name="economy-report"),
    path("calendarz/", CalendarView.as_view(), name="economy-calendarz"),
    path("calendarz/events/", CalendarEventsView.as_view(), name="economy-calendarz-events"),
    path("calendarz/events/<int:pk>/", CalendarEventView.as_view(), name="economy-calendarz-event"),
    path("calendarz/events/<int:pk>/skip/", CalendarEventSkipView.as_view(), name="economy-calendarz-event-skip"),
    path("calendarz/export/", CalendarExportView.as_view(), name="economy-calendarz-export"),
    path("calendarz/import/", CalendarImportView.as_view(), name="economy-calendarz-import"),
    path("inferno/", InfernoStateView.as_view(), name="economy-inferno"),
    path("inferno/deck/", InfernoDeckView.as_view(), name="economy-inferno-deck"),
    path("inferno/swipe/", InfernoSwipeView.as_view(), name="economy-inferno-swipe"),
    path("inferno/matches/", InfernoMatchesView.as_view(), name="economy-inferno-matches"),
    path("boardz/", BoardListView.as_view(), name="economy-boardz"),
    path("boardz/thread/<int:pk>/", BoardThreadView.as_view(), name="economy-boardz-thread"),
    path("boardz/post/<int:pk>/", BoardPostView.as_view(), name="economy-boardz-post"),
    path("boardz/post/<int:pk>/vote/", BoardVoteView.as_view(), name="economy-boardz-vote"),
    path("boardz/thread/<int:pk>/poll/", BoardPollView.as_view(), name="economy-boardz-poll"),
    path("boardz/search/", BoardSearchView.as_view(), name="economy-boardz-search"),
    path("boardz/<slug:key>/", BoardView.as_view(), name="economy-boardz-board"),
    path("block/", BlockView.as_view(), name="economy-block"),
    path("account/export/", AccountExportView.as_view(), name="economy-account-export"),
    path("account/delete/", AccountDeleteView.as_view(), name="economy-account-delete"),
    path("moods/", MoodCatalogView.as_view(), name="economy-moods"),
    path("social/", SocialView.as_view(), name="economy-social"),
    path("social/react/", SocialView.as_view(), {"action": "react"}, name="economy-social-react"),
    path("social/comment/", SocialView.as_view(), {"action": "comment"}, name="economy-social-comment"),
    path("social/rate/", SocialView.as_view(), {"action": "rate"}, name="economy-social-rate"),
    path("social/mood/", SocialView.as_view(), {"action": "mood"}, name="economy-social-mood"),
    # The player's heartbeat. Rating a track you never played was possible for
    # every post older than a minute — the age window gated the post, not the
    # listener. See models.ListenProgress.
    path("social/listened/", SocialView.as_view(), {"action": "listened"},
         name="economy-social-listened"),
    path("social/verify/", SocialVerifyView.as_view(), name="economy-social-verify"),
    # What the AI couldn't confirm goes to a person, not to a wall.
    path("social/reviews/", SocialReviewQueueView.as_view(), name="economy-social-reviews"),
    path("members/", MembersView.as_view(), name="economy-members"),
    path("reach/", ReachGatesView.as_view(), name="economy-reach"),
    path("members/<str:username>/", MemberProfileView.as_view(), name="economy-member"),
    # RateZ — every rating, classified for what it actually measures.
    # BadgeZ — a title you wear and an effect you feel.
    # LogicZ — every tab has an address, an icon, and something it says.
    path("logicz/", LogicZView.as_view(), name="economy-logicz"),
    path("ai/models/", AiModelView.as_view(), name="economy-ai-models"),
    path("badgez/", BadgezView.as_view(), name="economy-badgez"),
    path("thoroughz/", ThoroughZView.as_view(), name="economy-thoroughz"),
    path("inventoryz/", InventoryView.as_view(), name="economy-inventoryz"),
    path("inventoryz/ai/", InventoryAIView.as_view(), name="economy-inventoryz-ai"),
    path("superfanz/", SuperfanzView.as_view(), name="economy-superfanz"),
    path("bugz/", BugzView.as_view(), name="economy-bugz"),
    path("bugz/<int:pk>/", BugTriageView.as_view(), name="economy-bugz-triage"),
    path("badgez/gift/", BadgeGiftView.as_view(), name="economy-badgez-gift"),
    path("badgez/holders/", BadgeHoldersView.as_view(), name="economy-badgez-holders"),
    path("ratez/", RatezView.as_view(), name="economy-ratez"),
    path("ratez/kinds/", RatingKindsView.as_view(), name="economy-ratez-kinds"),
    path("takescorez/<int:pk>/skills/", TakeSkillsView.as_view(), name="economy-take-skills"),
    path("ratez/skills/", DeclaredSkillsView.as_view(), name="economy-ratez-skills"),
    path("ratez/queue/", RateQueueView.as_view(), name="economy-ratez-queue"),
    path("profile/checklist/", ProfileChecklistView.as_view(), name="economy-profile-checklist"),
    path("budgetz/goals/", BudgetGoalsView.as_view(), name="economy-budgetz-goals"),
    path("budgetz/catrules/", BudgetCatRulesView.as_view(), name="economy-budgetz-catrules"),
    path("budgetz/catrules/apply/", BudgetCatRulesApplyView.as_view(), name="economy-budgetz-catrules-apply"),
    path("budgetz/catrules/<int:pk>/", BudgetCatRuleView.as_view(), name="economy-budgetz-catrule"),
    path("budgetz/goals/<int:pk>/", BudgetGoalDetailView.as_view(), name="economy-budgetz-goal"),
    path("budgetz/", BudgetView.as_view(), name="economy-budgetz"),
    path("budgetz/line/<int:pk>/", BudgetLineView.as_view(), name="economy-budgetz-line"),
    path("budgetz/line/<int:pk>/split/", BudgetSplitView.as_view(), name="economy-budgetz-split"),
    path("budgetz/compare/", BudgetCompareView.as_view(), name="economy-budgetz-compare"),
    path("budgetz/trends/", BudgetTrendsView.as_view(), name="economy-budgetz-trends"),
    path("budgetz/export/", BudgetExportView.as_view(), name="economy-budgetz-export"),
    path("budgetz/import/", BudgetImportView.as_view(), name="economy-budgetz-import"),
    path("budgetz/rules/", BudgetRulesView.as_view(), name="economy-budgetz-rules"),
    path("budgetz/rules/post-due/", BudgetPostDueView.as_view(), name="economy-budgetz-rules-postdue"),
    path("budgetz/rules/auto/", BudgetAutoView.as_view(), name="economy-budgetz-rules-auto"),
    path("budgetz/rules/<int:pk>/", BudgetRuleView.as_view(), name="economy-budgetz-rule"),
    path("budgetz/rules/<int:pk>/post/", BudgetRuleActView.as_view(), name="economy-budgetz-rule-post"),
    path("budgetz/rules/<int:pk>/skip/", BudgetRuleSkipView.as_view(), name="economy-budgetz-rule-skip"),
    path("budgetz/earnings/", EarningsImportView.as_view(), name="economy-budgetz-earnings"),
    path("budgetz/limit/", BudgetLimitView.as_view(), name="economy-budgetz-limit"),
    path("budgetz/bank/session/", BudgetBankSessionView.as_view(), name="economy-budgetz-session"),
    path("budgetz/bank/link/", BudgetBankLinkView.as_view(), name="economy-budgetz-link"),
    path("budgetz/bank/sync/", BudgetBankSyncView.as_view(), name="economy-budgetz-sync"),
    path("budgetz/bank/<int:pk>/", BudgetBankUnlinkView.as_view(), name="economy-budgetz-unlink"),
    path("derivedz/", DerivedTermsView.as_view(), name="economy-derivedz"),
    path("postz/", PostsView.as_view(), name="economy-postz"),
    # Personalized discovery feed based on taste affinity and listening behavior.
    path("postz/discover/", DiscoveryFeedView.as_view(), name="economy-postz-discover"),
    # The price before the button, never after it.
    path("postz/cost/", PostCostView.as_view(), name="economy-postz-cost"),
    # No account needed — a public post by link, and the author behind it.
    path("postz/<int:pk>/", PublicPostView.as_view(), name="economy-postz-public"),
    path("public/members/<str:username>/", PublicProfileView.as_view(), name="economy-public-member"),
    path("public/browse/", PublicBrowseView.as_view(), name="economy-public-browse"),
    path("gallery/<str:username>/", GalleryView.as_view(), name="economy-gallery"),
    path("ai/energy/", AiEnergyView.as_view(), name="economy-ai-energy"),
    path("ghostboard/", GhostBoardView.as_view(), name="economy-ghostboard"),
    path("writecoach/<int:pk>/rank/", GhostRankView.as_view(), name="economy-writecoach-rank"),
    path("writecoach/<int:pk>/skills/", WriteSkillsView.as_view(), name="economy-writecoach-skills"),
    path("writecoach/<int:pk>/", WriteScoreView.as_view(), name="economy-writecoach-read"),
    path("writecoach/", WriteCoachView.as_view(), name="economy-writecoach"),
    path("characterz/", CharactersView.as_view(), name="economy-characterz"),
    path("characterz/<int:pk>/", CharacterDetailView.as_view(), name="economy-character"),
    path("animez/", AnimeConnectZView.as_view(), name="economy-animez"),
    path("animez/plan/", AnimePlanView.as_view(), name="economy-animez-plan"),
    path("animez/<int:pk>/", AnimeWorkView.as_view(), name="economy-animez-work"),
    path("animez/<int:pk>/render/", AnimeRenderView.as_view(), name="economy-animez-render"),
    path("mangaz/", MangaPagesView.as_view(), name="economy-mangaz"),
    path("mangaz/<int:pk>/", MangaPageView.as_view(), name="economy-manga-page"),
    path("mangaz/<int:pk>/panel/<int:n>/draw/", MangaPanelDrawView.as_view(), name="economy-manga-draw"),
    path("views/post/<int:pk>/share/", ViewShareView.as_view(), name="economy-views-share"),
    path("funnel/share/", FunnelShareView.as_view(), name="economy-funnel-share"),
    # Nothing is a dead end: every app this post can open in, and the price of
    # each before it is spent.
    path("postz/drafts/", PostDraftsView.as_view(), name="economy-postz-drafts"),
    path("postz/drafts/<int:pk>/", PostDraftView.as_view(), name="economy-postz-draft"),
    path("postz/<int:pk>/poll/", PostPollView.as_view(), name="economy-postz-poll"),
    path("postz/<int:pk>/save/", PostSaveView.as_view(), name="economy-postz-save"),
    path("postz/<int:pk>/embed-play/", EmbedPlayView.as_view(), name="economy-postz-embed-play"),
    path("postz/<int:pk>/promote/", PromoteView.as_view(), name="economy-postz-promote"),
    path("postz/<int:pk>/promote/decline/", PromoDeclineView.as_view(), name="economy-postz-promote-decline"),
    path("promoz/open/", PromoOpenView.as_view(), name="economy-promoz-open"),
    path("postz/<int:pk>/open/", PostOpenView.as_view(), name="economy-postz-open"),
    path("postz/<int:pk>/join/", PostJoinView.as_view(), name="economy-postz-join"),
    path("postz/<int:pk>/playlists/", PostPlaylistAppearancesView.as_view(), name="economy-postz-playlists"),
    path("postz/<int:pk>/collabs/", PostCollabsView.as_view(), name="economy-postz-collabs"),
    # The return leg: a post made in OCC opens back in OCC with its prompt.
    path("postz/<int:pk>/occ/", PostOccWorkView.as_view(), name="economy-postz-occ"),
    # A post populates a release: the song, the video, the cover and the lyrics
    # are already the four assets a distributor asks for.
    path("postz/<int:pk>/distribute/", PostDistributeView.as_view(), name="economy-postz-distribute"),
    # Progress toward BattleZ/CollabZ eligibility: ratings needed and current progress.
    path("postz/<int:pk>/progression/", PostProgressionView.as_view(), name="economy-postz-progression"),
    path("postz/<int:pk>/share/", PostShareView.as_view(), name="economy-postz-share"),
    path("postz/<int:pk>/sale/", PostSaleView.as_view(), name="economy-postz-sale"),
    path("postz/<int:pk>/delete/", PostDeleteView.as_view(), name="economy-postz-delete"),
    path("postz/embeds/", PostEmbedsView.as_view(), name="economy-postz-embeds"),
    path("submissions/", SubmissionsView.as_view(), name="economy-submissions"),
    # JournalZ — the diary. Private by default, which is the one thing here
    # that isn't like PostZ, so the share is its own deliberate endpoint and
    # quotes what it costs and who it tells before it does either.
    path("journalz/", JournalZView.as_view(), name="economy-journalz"),
    path("journalz/cost/", JournalCostView.as_view(), name="economy-journalz-cost"),
    # On This Day (free) and the formatted export (Premium, through the standard gate).
    path("journalz/lookback/", JournalLookbackView.as_view(), name="economy-journalz-lookback"),
    path("journalz/export/", JournalExportView.as_view(), name="economy-journalz-export"),
    path("journalz/journals/", JournalsView.as_view(), name="economy-journalz-journals"),
    path("journalz/journals/<int:pk>/", JournalDetailView.as_view(), name="economy-journalz-journal"),
    path("journalz/reminder/", JournalReminderView.as_view(), name="economy-journalz-reminder"),
    path("journalz/onthisday/", JournalOnThisDayView.as_view(), name="economy-journalz-onthisday"),
    path("journalz/calendar/", JournalCalendarView.as_view(), name="economy-journalz-calendar"),
    path("journalz/where/", JournalWhereView.as_view(), name="economy-journalz-where"),
    path("journalz/media/", JournalMediaView.as_view(), name="economy-journalz-media"),
    path("journalz/stats/", JournalStatsView.as_view(), name="economy-journalz-stats"),
    path("journalz/tags/", JournalTagsView.as_view(), name="economy-journalz-tags"),
    path("journalz/prompts/", JournalPromptsView.as_view(), name="economy-journalz-prompts"),
    path("partcredit/", PartCreditsView.as_view(), name="economy-partcredit"),
    path("partcredit/work/<str:app>/<str:work>/", PartCreditWorkView.as_view(), name="economy-partcredit-work"),
    path("partcredit/crew/", PartCreditCrewView.as_view(), name="economy-partcredit-crew-all"),
    path("partcredit/crew/<str:app>/<str:work>/", PartCreditCrewView.as_view(), name="economy-partcredit-crew"),
    path("partcredit/<int:pk>/", PartCreditDetailView.as_view(), name="economy-partcredit-detail"),
    path("journalz/templates/", JournalTemplatesView.as_view(), name="economy-journalz-templates"),
    path("journalz/templates/<int:pk>/", JournalTemplateDetailView.as_view(), name="economy-journalz-template"),
    path("journalz/trash/", JournalTrashView.as_view(), name="economy-journalz-trash"),
    path("journalz/trash/<int:pk>/", JournalTrashEntryView.as_view(), name="economy-journalz-trash-entry"),
    path("journalz/<int:pk>/", JournalEntryView.as_view(), name="economy-journalz-entry"),
    path("journalz/<int:pk>/share/", JournalShareView.as_view(), name="economy-journalz-share"),
    # QuestZ — the Energy on-ramp for members who have no reach yet.
    path("questz/", QuestBoardView.as_view(), name="economy-questz"),
    path("questz/<str:quest_id>/claim/", QuestClaimView.as_view(), name="economy-questz-claim"),
    # PlaylistZ — Music ConnectZ posts and outside distro links in one order.
    path("playlistz/", PlaylistsView.as_view(), name="economy-playlistz"),
    path("playlistz/appearances/", MyAppearancesView.as_view(), name="economy-playlist-appearances"),
    path("playlistz/<int:pk>/", PlaylistDetailView.as_view(), name="economy-playlist"),
    path("playlistz/<int:pk>/save/", PlaylistSaveView.as_view(), name="economy-playlist-save"),
    path("playlistz/<int:pk>/copy/", PlaylistCopyView.as_view(), name="economy-playlist-copy"),
    path("playlistz/<int:pk>/items/", PlaylistItemsView.as_view(), name="economy-playlist-items"),
    path("playlistz/<int:pk>/items/<int:item_pk>/", PlaylistItemDetailView.as_view(), name="economy-playlist-item"),
    path("playlistz/<int:pk>/reorder/", PlaylistReorderView.as_view(), name="economy-playlist-reorder"),
    path("playlistz/<int:pk>/collaborators/", PlaylistCollaboratorsView.as_view(), name="economy-playlist-collaborators"),
    path("link/click/", LinkClickView.as_view(), name="economy-link-click"),
    path("link/tallies/", LinkTalliesView.as_view(), name="economy-link-tallies"),
    # WidgetZ — a link that opens on the screen instead of taking the member
    # off it. GET is the policy (who may frame a page, what a visit pays);
    # POST resolves one link into the widget it becomes.
    path("widgetz/", WidgetZView.as_view(), name="economy-widgetz"),
    path("widgetz/open/", WidgetOpenView.as_view(), name="economy-widgetz-open"),
    # The house rules, in one place so no screen retypes one. Open logged-out:
    # the one about how many accounts a person gets is needed on the signup
    # form, which is the one screen where nobody is signed in yet.
    path("rulez/", RulezView.as_view(), name="economy-rulez"),
    path("classz/", ClassZView.as_view(), name="economy-classz"),
    # What a poster asks of whoever joins (RequirementZ): the lists to pick from and where the caller stands.
    path("requirementz/", RequirementZView.as_view(), name="economy-requirementz"),
    path("priorities/", PrioritiesView.as_view(), name="economy-priorities"),
    # Logged-out: which coaches a stranger can reach without an account.
    path("trialdoorz/", TrialDoorsView.as_view(), name="economy-trial-doors"),
    # Public funnel headline stats for non-authenticated trial visitors.
    path("trial/public/stats/", TrialPublicStatsView.as_view(), name="economy-trial-public-stats"),
    # Email a trial score and remind them to send another take (retake.py).
    path("trial/remind/", RetakeRemindView.as_view(), name="economy-trial-remind"),
    path("trial/remind/stop/", RetakeStopView.as_view(), name="economy-trial-remind-stop"),
    path("tiers/", PublicTiersView.as_view(), name="economy-public-tiers"),
    # PersonalitieZ axes — one list, read by the profile toggles, every
    # member search filter, and VybeZ.
    path("personalityz/", PersonalityAxesView.as_view(), name="economy-personalityz"),
    path("interestz/", InterestCatalogView.as_view(), name="economy-interestz"),
    path("interestz/scan/", InterestScanView.as_view(), name="economy-interestz-scan"),
    path("interestz/save/", InterestSaveView.as_view(), name="economy-interestz-save"),
    # The questionnaire, open logged-out like the trial take.
    path("personalityz/test/", PersonalityTestView.as_view(), name="economy-personalityz-test"),
    # ReligionZ — the closed list of 50, read by the profile picker and every
    # member search filter. Same shape as personalityz above.
    path("religionz/", ReligionsView.as_view(), name="economy-religionz"),
    path("politicz/", PoliticsView.as_view(), name="economy-politicz"),
    path("politicz/test/", PoliticsQuizView.as_view(), name="economy-politicz-test"),
    path("welcome/stop/", WelcomeStopView.as_view(), name="economy-welcome-stop"),
    path("welcome/email/", WelcomeEmailPrefView.as_view(), name="economy-welcome-email"),
    # LanguageZ — the closed list of 50, grouped by region. Same shape.
    path("languagez/", LanguagesView.as_view(), name="economy-languagez"),
    path("signbonus/", SignBonusView.as_view(), name="economy-signbonus"),
    # What rating, voting, commenting and answering a stranger pay — stated
    # before the act, because none of them cost anything and a reward found
    # out by accident is a coincidence.
    path("karmaz/", KarmaRewardsView.as_view(), name="economy-karmaz"),
    # Lilith — the task manager. One GET builds the whole board because it
    # renders on every open, and the reward table rides with it so every
    # price is on screen before anything is pressed.
    path("lilith/", LilithBoardView.as_view(), name="economy-lilith"),
    path("lilith/tasks/", LilithTaskListView.as_view(), name="economy-lilith-tasks"),
    path("lilith/starters/", LilithStarterAddView.as_view(), name="economy-lilith-starters"),
    path("lilith/auto/", LilithAutoView.as_view(), name="economy-lilith-auto"),
    path("lilith/move/", LilithMoveView.as_view(), name="economy-lilith-move"),
    path("lilith/budget/", LilithBudgetView.as_view(), name="economy-lilith-budget"),
    path("lilith/tasks/<int:task_id>/goahead/", LilithGoAheadView.as_view(), name="economy-lilith-goahead"),
    path("lilith/projects/", LilithProjectListView.as_view(), name="economy-lilith-projects"),
    path("lilith/projects/<int:pk>/", LilithProjectDetailView.as_view(), name="economy-lilith-project"),
    path("lilith/projects/<int:pk>/headings/", LilithHeadingListView.as_view(), name="economy-lilith-headings"),
    path("lilith/areas/", LilithAreaListView.as_view(), name="economy-lilith-areas"),
    path("lilith/areas/<int:pk>/", LilithAreaDetailView.as_view(), name="economy-lilith-area"),
    path("lilith/headings/<int:pk>/", LilithHeadingDetailView.as_view(), name="economy-lilith-heading"),
    path("lilith/trash/", LilithTrashView.as_view(), name="economy-lilith-trash"),
    path("lilith/tasks/<int:task_id>/", LilithTaskDetailView.as_view(),
         name="economy-lilith-task"),
    path("lilith/tasks/<int:task_id>/checklist/", LilithCheckListView.as_view(), name="economy-lilith-checklist"),
    path("lilith/logbook/", LilithLogbookView.as_view(), name="economy-lilith-logbook"),
    path("lilith/tasks/<int:task_id>/reopen/", LilithReopenView.as_view(), name="economy-lilith-reopen"),
    path("lilith/tasks/<int:task_id>/snooze/", LilithSnoozeView.as_view(), name="economy-lilith-snooze"),
    path("lilith/tasks/<int:task_id>/checklist/<int:item_id>/", LilithCheckItemView.as_view(),
         name="economy-lilith-check-item"),
    path("lilith/tasks/<int:task_id>/complete/", LilithTaskCompleteView.as_view(),
         name="economy-lilith-task-complete"),
    # Lilith tags — one more door on a task (lilith_tags.py). Owner-only, pays nothing.
    path("lilith/tags/", LilithTagListView.as_view(), name="economy-lilith-tags"),
    path("lilith/tag/", LilithTagCreateView.as_view(), name="economy-lilith-tag"),
    path("lilith/tag/<int:tag_id>/", LilithTagDetailView.as_view(),
         name="economy-lilith-tag-detail"),
    path("lilith/routines/", LilithRoutineListView.as_view(),
         name="economy-lilith-routines"),
    path("lilith/routines/<int:routine_id>/", LilithRoutineDetailView.as_view(),
         name="economy-lilith-routine"),
    path("lilith/sponsor/", LilithSponsorView.as_view(), name="economy-lilith-sponsor"),
    # BodieZ — strength training and workout planning. v1: library, routines,
    # session log, and a progress read built from logged sets, not a formula.
    path("bodiez/exercises/", BodieZExercisesView.as_view(), name="economy-bodiez-exercises"),
    path("bodiez/exercises/custom/", BodieZCustomExerciseView.as_view(), name="economy-bodiez-custom-exercise"),
    path("bodiez/exercises/custom/<int:exercise_id>/", BodieZCustomExerciseDetailView.as_view(),
         name="economy-bodiez-custom-exercise-detail"),
    path("bodiez/exercises/<int:exercise_id>/history/", BodieZExerciseHistoryView.as_view(),
         name="economy-bodiez-exercise-history"),
    path("bodiez/custom-days/", BodieZCustomDaysView.as_view(), name="economy-bodiez-custom-days"),
    path("bodiez/custom-days/<int:day_id>/", BodieZCustomDayDetailView.as_view(),
         name="economy-bodiez-custom-day"),
    path("bodiez/pair/", BodieZPairView.as_view(), name="economy-bodiez-pair"),
    path("bodiez/routines/", BodieZRoutinesView.as_view(), name="economy-bodiez-routines"),
    path("bodiez/routines/redeem/", BodieZRoutineRedeemView.as_view(), name="economy-bodiez-routine-redeem"),
    path("bodiez/routines/<int:routine_id>/share/", BodieZRoutineShareView.as_view(),
         name="economy-bodiez-routine-share"),
    path("bodiez/routines/<int:routine_id>/copy/", BodieZRoutineCopyView.as_view(),
         name="economy-bodiez-routine-copy"),
    path("bodiez/sessions/<int:session_id>/add-lifts/", BodieZSessionAddLiftsView.as_view(),
         name="economy-bodiez-session-add-lifts"),
    path("bodiez/sessions/<int:session_id>/routine/", BodieZSessionRoutineView.as_view(),
         name="economy-bodiez-session-routine"),
    path("postz/<int:pk>/parts/", PostPartsView.as_view(), name="economy-post-parts"),
    path("bodiez/routines/<int:routine_id>/add-lifts/", BodieZRoutineAddLiftsView.as_view(),
         name="economy-bodiez-routine-add-lifts"),
    path("bodiez/routines/<int:routine_id>/thorough/", BodieZRoutineThoroughView.as_view(),
         name="economy-bodiez-routine-thorough"),
    path("bodiez/routines/<int:routine_id>/", BodieZRoutineDetailView.as_view(),
         name="economy-bodiez-routine"),
    path("bodiez/float/", BodieZFloatStateView.as_view(), name="economy-bodiez-float"),
    path("health/", HealthStateView.as_view(), name="economy-health"),
    path("health/pair/", HealthPairView.as_view(), name="economy-health-pair"),
    path("health/link/", HealthLinkView.as_view(), name="economy-health-link"),
    path("health/steps/", HealthStepsView.as_view(), name="economy-health-steps"),
    path("bodiez/sessions/<int:session_id>/ping/", BodieZSessionPingView.as_view(), name="economy-bodiez-session-ping"),
    path("bodiez/sessions/<int:session_id>/float/", BodieZSessionFloatView.as_view(), name="economy-bodiez-session-float"),
    path("bodiez/autotrim/", BodieZAutoTrimStateView.as_view(), name="economy-bodiez-autotrim"),
    path("bodiez/sessions/<int:session_id>/autotrim/", BodieZSessionAutoTrimView.as_view(), name="economy-bodiez-session-autotrim"),
    path("bodiez/sessions/", BodieZSessionsView.as_view(), name="economy-bodiez-sessions"),
    path("bodiez/routines/plan/", BodieZRoutinePlanView.as_view(), name="economy-bodiez-routine-plan"),
    path("bodiez/sessions/log/", BodieZSessionLogView.as_view(), name="economy-bodiez-session-log"),
    path("bodiez/sessions/past/", BodieZPastSessionView.as_view(), name="economy-bodiez-past-session"),
    path("bodiez/sessions/<int:session_id>/", BodieZSessionDetailView.as_view(),
         name="economy-bodiez-session"),
    path("bodiez/sessions/<int:session_id>/summary/", BodieZSessionSummaryView.as_view(),
         name="economy-bodiez-session-summary"),
    path("bodiez/sessions/<int:session_id>/ai-coach/", BodieZSessionAICoachView.as_view(),
         name="economy-bodiez-session-ai-coach"),
    path("bodiez/sessions/<int:session_id>/write/", BodieZSessionWriteView.as_view(),
         name="economy-bodiez-session-write"),
    path("bodiez/sessions/<int:session_id>/sets/", BodieZSetsView.as_view(),
         name="economy-bodiez-sets"),
    path("bodiez/sessions/<int:session_id>/sets/<int:set_id>/", BodieZSetDetailView.as_view(),
         name="economy-bodiez-set-detail"),
    path("bodiez/sessions/<int:session_id>/order/", BodieZSetOrderView.as_view(),
         name="economy-bodiez-set-order"),
    path("bodiez/lb-fix/", BodieZLbFixView.as_view(), name="economy-bodiez-lb-fix"),
    path("bodiez/progress/", BodieZProgressView.as_view(), name="economy-bodiez-progress"),
    path("bodiez/lift-notes/", BodieZLiftNotesView.as_view(), name="economy-bodiez-lift-notes"),
    path("bodiez/exercises/<int:exercise_id>/note/", BodieZLiftNoteView.as_view(), name="economy-bodiez-lift-note"),
    path("bodiez/lift-rests/", BodieZLiftRestsView.as_view(), name="economy-bodiez-lift-rests"),
    path("bodiez/exercises/<int:exercise_id>/rest/", BodieZLiftRestView.as_view(), name="economy-bodiez-lift-rest"),
    path("bodiez/calendar/", BodieZCalendarView.as_view(), name="economy-bodiez-calendar"),
    path("bodiez/lifts/", BodieZLiftsView.as_view(), name="economy-bodiez-lifts"),
    path("bodiez/exercises/<int:exercise_id>/progress/", BodieZLiftProgressView.as_view(), name="economy-bodiez-lift-progress"),
    path("bodiez/routines/shared/", BodieZSharedRoutinesView.as_view(), name="economy-bodiez-shared-routines"),
    path("bodiez/routines/shared/<int:pk>/copy/", BodieZSharedCopyView.as_view(), name="economy-bodiez-shared-copy"),
    path("bodiez/routines/<int:pk>/publish/", BodieZRoutinePublishView.as_view(), name="economy-bodiez-routine-publish"),
    path("bodiez/measurements/", BodieZMeasurementsView.as_view(), name="economy-bodiez-measurements"),
    path("bodiez/measurements/<int:pk>/", BodieZMeasurementDetailView.as_view(), name="economy-bodiez-measurement"),
    path("bodiez/board/", BodieZBoardView.as_view(), name="economy-bodiez-board"),
    path("bodiez/access/", BodieZAccessView.as_view(), name="economy-bodiez-access"),
    path("bodiez/bodymap/", BodieZBodyMapView.as_view(), name="economy-bodiez-bodymap"),
    path("bodiez/coach/", BodieZCoachView.as_view(), name="economy-bodiez-coach"),
    path("bodiez/goals/", BodieZGoalsView.as_view(), name="economy-bodiez-goals"),
    path("bodiez/goals/<int:goal_id>/", BodieZGoalDetailView.as_view(), name="economy-bodiez-goal"),
    path("bodiez/weightlog/", BodieZWeightLogView.as_view(), name="economy-bodiez-weightlog"),
    path("bodiez/steps/", BodieZStepsView.as_view(), name="economy-bodiez-steps"),
    path("bodiez/stepz/coach/", BodieZStepCoachView.as_view(), name="economy-bodiez-stepz-coach"),
    path("bodiez/recovery/", BodieZRecoveryView.as_view(), name="economy-bodiez-recovery"),
    path("bodiez/trial/", BodieZTrialView.as_view(), name="economy-bodiez-trial"),
    path("bodiez/ai/", BodieZAIView.as_view(), name="economy-bodiez-ai"),
    path("bodiez/ai/read/", BodieZAIReadView.as_view(), name="economy-bodiez-ai-read"),
    path("bodiez/ai/form/", BodieZAIFormView.as_view(), name="economy-bodiez-ai-form"),
    path("bodiez/ai/<int:read_id>/", BodieZAIDetailView.as_view(), name="economy-bodiez-ai-detail"),
    path("offerz/funnel/", FunnelOffersView.as_view(), name="economy-funnel-offers"),
    path("offerz/funnel/redeem/", FunnelOfferRedeemView.as_view(),
         name="economy-funnel-offer-redeem"),
    path("nexttake/", NextTakeView.as_view(), name="economy-nexttake"),
    path("tabopen/", TabOpenView.as_view(), name="economy-tabopen"),
    path("memberstep/", MemberStepView.as_view(), name="economy-memberstep"),
    path("owner/charts/shared/", SharedChartsView.as_view(), name="economy-owner-charts-shared"),
    path("owner/purchases/", OwnerPurchasesView.as_view(), name="economy-owner-purchases"),
    path("owner/members/path/", MemberPathView.as_view(), name="economy-memberpath"),
    path("tabopen/summary/", TabOpenSummaryView.as_view(), name="economy-tabopen-summary"),
    path("offerz/catalog/", FunnelCatalogView.as_view(),
         name="economy-funnel-catalog"),
    # One voice, set once and followed by every surface a model writes through.
    path("voicez/", VoiceZView.as_view(), name="economy-voicez"),
    path("version/", AppVersionView.as_view(), name="economy-version"),
    path("voicez/voices/", VoicesView.as_view(), name="economy-voicez-voices"),
    path("voicez/voices/<int:pk>/", VoiceDetailView.as_view(), name="economy-voicez-voice"),
    path("voicez/preview/", VoicePreviewView.as_view(), name="economy-voicez-preview"),
    path("voicez/guide/", GuideRewriteView.as_view(), name="economy-voicez-guide"),
    # DupeZ — one person, one account. Groups, the member's claim on their own
    # other account, the owner's review queue, and the owner override.
    path("dupez/", DupeZView.as_view(), name="economy-dupez"),
    path("dupez/claim/", DupeZClaimView.as_view(), name="economy-dupez-claim"),
    path("dupez/review/", DupeZReviewView.as_view(), name="economy-dupez-review"),
    # The account being claimed answers for itself — a weak signal is a
    # coincidence as often as a person, and they are the only party that knows.
    path("dupez/verify/", DupeZVerifyView.as_view(), name="economy-dupez-verify"),
    path("dupez/delete/", DupeZDeleteView.as_view(), name="economy-dupez-delete"),
    # The system-raised half of the queue: a new account made from an address
    # another account was made from. A flag, never a block and never a delete.
    path("dupez/flags/", DupeZFlagsView.as_view(), name="economy-dupez-flags"),
    # What was heard in a DirectZ work's audio, and the member's answer to it.
    # A match is named before they publish — never after, and never a block.
    path("directz/<int:pk>/copyright/", DirectZCopyrightView.as_view(),
         name="economy-directz-copyright"),
    # A collab is where the finished master usually lands, so it releases too.
    path("collab/<int:pk>/distribute/", CollabDistributeView.as_view(), name="economy-collab-distribute"),
    path("royalty/ratings/", RoyaltyRatingsView.as_view(), name="economy-royalty-ratings"),
    path("skillz-coach/", SkillzCoachView.as_view(), name="economy-skillz-coach"),
    path("collab/<int:pk>/accept/", CollabAcceptView.as_view(), name="economy-collab-accept"),
    path("collab/<int:pk>/split/", CollabSplitView.as_view(), name="economy-collab-split"),
    # VenueZ — CollabZ when everyone is in the same room. The quote is on the
    # listing, not behind the booking, because the price of turning up has to
    # be readable before anybody agrees to turn up.
    path("venuez/", VenueListView.as_view(), name="economy-venuez"),
    path("venuez/<int:pk>/", VenueDetailView.as_view(), name="economy-venue"),
    path("venuez/<int:pk>/book/", VenueBookView.as_view(), name="economy-venue-book"),
    # The price for the skills and hours actually asked for, before the ask.
    path("venuez/<int:pk>/quote/", VenueQuoteView.as_view(), name="economy-venue-quote"),
    path("venuez/bookings/<int:pk>/respond/", VenueBookingRespondView.as_view(),
         name="economy-venue-respond"),
    path("venuez/bookings/<int:pk>/cancel/", VenueBookingCancelView.as_view(),
         name="economy-venue-cancel"),
    # Attendance-gated, unlike a battle and unlike a collab split. Somebody
    # who was not in the room has nothing to report about it.
    path("venuez/<int:pk>/rate/", VenueRateView.as_view(), name="economy-venue-rate"),
    # LabelZ — public label groups and e-signed artist agreements. Neither
    # route existed before this; every load of the tab 404'd.
    path("labelz/", LabelListCreateView.as_view(), name="economy-labelz"),
    path("labelz/<int:pk>/", LabelDetailView.as_view(), name="economy-label"),
    path("labelz/contracts/<int:pk>/advances/", AdvanceView.as_view(), name="economy-label-advances"),
    path("labelz/advances/<int:pk>/", AdvanceLineView.as_view(), name="economy-label-advance-line"),
    path("labelz/advances/<int:pk>/confirm/", AdvanceLineView.as_view(), name="economy-label-advance-confirm"),
    path("labelz/contracts/", LabelContractsView.as_view(), name="economy-label-contracts"),
    path("labelz/contracts/<int:pk>/<str:action>/", LabelContractActionView.as_view(),
         name="economy-label-contract-action"),
    # The work going back and forth: v1 down, v2 up.
    # A finished collab becomes ONE post, owned by everyone who made it.
    path("collab/<int:pk>/post/", CollabPostView.as_view(), name="economy-collab-post"),
    # What the deal is looking for, so the right person can find it.
    path("collab/<int:pk>/needs/", CollabNeedsView.as_view(), name="economy-collab-needs"),
    path("collab/<int:pk>/space/", CollabSpaceView.as_view(), name="economy-collab-space"),
    path("collab/<int:pk>/space/files/", CollabSpaceFilesView.as_view(), name="economy-collab-space-files"),
    path("collab/<int:pk>/space/sounds/", CollabSpaceSoundView.as_view(), name="economy-collab-space-sounds"),
    path("collab/<int:pk>/space/session/", CollabSpaceSessionView.as_view(), name="economy-collab-space-session"),
    path("collab/<int:pk>/space/files/<int:fid>/", CollabSpaceFileView.as_view(), name="economy-collab-space-file"),
    path("collab/<int:pk>/space/files/<int:fid>/turn/", CollabSpaceTurnView.as_view(), name="economy-collab-space-turn"),
    path("collab/<int:pk>/space/files/<int:fid>/versions/<int:n>/", CollabSpaceVersionView.as_view(), name="economy-collab-space-version"),
    path("collab/shared/<str:token>/", SharedTakeView.as_view(), name="economy-collab-shared-take"),
    path("collab/<int:pk>/files/", CollabFilesView.as_view(), name="economy-collab-files"),
    path("collab/<int:pk>/files/<int:file_id>/", CollabFileDetailView.as_view(), name="economy-collab-file"),
    path("distributez/releases/", ReleasesView.as_view(), name="economy-releases"),
    path("distributez/releases/<int:pk>/", ReleaseDetailView.as_view(), name="economy-release"),
    path("distributez/releases/<int:pk>/submit/", ReleaseSubmitView.as_view(), name="economy-release-submit"),
    path("distributez/queue/", ReleaseQueueView.as_view(), name="economy-release-queue"),
    path("distributez/transcode/", TranscodeView.as_view(), name="economy-distributez-transcode"),
    path("distributez/lyrics/", LyricsView.as_view(), name="economy-distributez-lyrics"),
    path("adz/", AdzView.as_view(), name="economy-adz"),
    path("adz/<int:pk>/", AdDetailView.as_view(), name="economy-adz-detail"),
    path("adz/<int:pk>/reward/", AdRewardView.as_view(), name="economy-adz-reward"),
    path("adz/admob-config/", AdmobConfigView.as_view(), name="economy-admob-config"),
    path("adz/admob-ssv/", AdmobSsvView.as_view(), name="economy-admob-ssv"),
    path("offerz/", OfferzView.as_view(), name="economy-offerz"),
    path("offerz/callback/", OfferzCallbackView.as_view(), name="economy-offerz-callback"),
    path("directz/", DirectZWorksView.as_view(), name="economy-directz"),
    path("directz/<int:pk>/rate/", DirectZRateView.as_view(), name="economy-directz-rate"),
    path("merch/", MerchView.as_view(), name="economy-merch"),
    path("merch/shop/", ShopView.as_view(), name="economy-merch-shop"),
    path("merch/shop/<int:pk>/", ShopDesignView.as_view(), name="economy-merch-shop-design"),
    path("merch/shop/<int:pk>/buy/", ShopBuyView.as_view(), name="economy-merch-shop-buy"),
    path("merch/sales/", MerchSalesView.as_view(), name="economy-merch-sales"),
    path("merch/public/", MerchPublicView.as_view(), name="economy-merch-public"),
    path("merch/orders/", MerchOrdersView.as_view(), name="economy-merch-orders"),
    path("merch/orders/<int:pk>/", MerchOrderView.as_view(), name="economy-merch-order"),
    path("merch/<int:pk>/files/", MerchFilesView.as_view(), name="economy-merch-files"),
    path("merch/files/<int:pk>/", MerchFileView.as_view(), name="economy-merch-file"),
    path("merch/photo/<str:ref>/<str:name>", MerchPhotoView.as_view(), name="economy-merch-photo"),
    path("merch/take/<str:token>/", MerchTakeView.as_view(), name="economy-merch-take"),
    path("merch/<int:pk>/", MerchDetailView.as_view(), name="economy-merch-detail"),
    path("merch/<int:pk>/buy/", MerchBuyView.as_view(), name="economy-merch-buy"),
    path("merch/purchases/<int:pk>/refund/", MerchRefundView.as_view(), name="economy-merch-refund"),
    path("collab/", CollabDealsView.as_view(), name="economy-collab"),
    path("collab/<int:pk>/", CollabDetailView.as_view(), name="economy-collab-detail"),
    path("collab/<int:pk>/fund/", CollabFundView.as_view(), name="economy-collab-fund"),
    path("collab/<int:pk>/advance/", CollabAdvanceView.as_view(), name="economy-collab-advance"),
    path("collab/<int:pk>/deliver/", CollabDeliverView.as_view(), name="economy-collab-deliver"),
    path("collab/<int:pk>/release/", CollabReleaseView.as_view(), name="economy-collab-release"),
    path("collab/<int:pk>/dispute/", CollabDisputeView.as_view(), name="economy-collab-dispute"),
    path("collab/<int:pk>/refund/", CollabRefundView.as_view(), name="economy-collab-refund"),
    path("parcel/", ParcelCampaignView.as_view(), name="economy-parcel"),
    path("parcel/email-pref/", ParcelEmailPrefView.as_view(), name="economy-parcel-email-pref"),
    path("parcel/unsubscribe/", ParcelUnsubscribeView.as_view(), name="economy-parcel-unsubscribe"),
    path("parcel/<int:pk>/", ParcelCampaignDetailView.as_view(), name="economy-parcel-detail"),
    path("parcel/preview/", ParcelPreviewView.as_view(), name="economy-parcel-preview"),
    path("parcel/groups/", ParcelGroupView.as_view(), name="economy-parcel-groups"),
    path("parcel/groups/<int:pk>/", ParcelGroupDetailView.as_view(), name="economy-parcel-group"),
    path("parcel/report/", ParcelReportView.as_view(), name="economy-parcel-report"),
    path("parcel/export/", ParcelExportView.as_view(), name="economy-parcel-export"),
    path("parcel/followers/", ParcelFollowersView.as_view(), name="economy-parcel-followers"),
    path("parcel/sequences/", ParcelSequencesView.as_view(), name="economy-parcel-sequences"),
    path("parcel/sequences/preview/", ParcelSequencePreviewView.as_view(), name="economy-parcel-sequence-preview"),
    path("parcel/sequences/stop/", ParcelSequenceStopView.as_view(), name="economy-parcel-sequence-stop"),
    path("parcel/sequences/<int:pk>/", ParcelSequenceDetailView.as_view(), name="economy-parcel-sequence"),
    path("parcel/templates/", ParcelTemplateView.as_view(), name="economy-parcel-templates"),
    path("parcel/c/<str:token>/", ParcelClickView.as_view(), name="economy-parcel-click"),
    path("cleanconnectz/dupes/", CleanDupesView.as_view(), name="economy-clean-dupes"),
    path("dawz/pro/", DawProView.as_view(), name="economy-daw-pro"),
    path("autotopup/", AutoTopUpView.as_view(), name="economy-autotopup"),
    path("autotopup/<int:pk>/cancel/", AutoTopUpCancelView.as_view(), name="economy-autotopup-cancel"),
    path("identity/", IdentityView.as_view(), name="economy-identity"),
    # MetZ, TunerZ, ChordZ, DrumZ — practice tool tracking and cross-pollination
    path("metz/sessions/", PracticeSessionView.as_view(), name="economy-metz-sessions"),
    path("drumz/patterns/", DrumPatternView.as_view(), name="economy-drumz-patterns"),
    path("drumz/patterns/<int:pattern_id>/", DrumPatternDetailView.as_view(), name="economy-drumz-pattern"),
    path("drumz/patterns/public/", PublicDrumPatternView.as_view(), name="economy-drumz-patterns-public"),
    path("metz/preferences/", ToolPreferenceView.as_view(), name="economy-metz-preferences"),
    path("drumz/share/", PatternShareView.as_view(), name="economy-drumz-share"),
    path("tunerz/drills/", DrillTakeView.as_view(), name="economy-tunerz-drills"),
    path("coach/observations/", CoachObservationsView.as_view(), name="economy-coach-observations"),
    path("takes/<int:upload_id>/analysis/", TakeAnalysisView.as_view(), name="economy-take-analysis"),
    # LeaderboardZ — competition drives conversions. All metrics are substance.
    path("leaderboardz/", LeaderboardsView.as_view(), name="economy-leaderboardz"),
    path("leaderboardz/xp/<str:app_key>/", InstrumentLeaderboardView.as_view(), name="economy-leaderboardz-xp"),
    # LessonZ — Lesson marketplace (Path 3 monetization)
    path("lessonz/profile/", CoachProfileView.as_view(), name="economy-lessonz-profile"),
    path("lessonz/coach/<int:coach_id>/reviews/", CoachReviewsView.as_view(), name="economy-lessonz-coach-reviews"),
    path("lessonz/review/", StudentReviewView.as_view(), name="economy-lessonz-review"),
    path("lessonz/coaches/", coaches_list_view, name="economy-lessonz-coaches"),
    # ImprovemenZ — Gap 3 improvement loop (goals, drill prescriptions, accountability)
    path("improvementz/goals/", GoalListView.as_view(), name="economy-improvementz-goals"),
    path("improvementz/goals/<int:goal_id>/", GoalDetailView.as_view(), name="economy-improvementz-goal-detail"),
    path("improvementz/drills/", DrillPrescriptionListView.as_view(), name="economy-improvementz-drills"),
    path("improvementz/drills/<int:drill_id>/complete/", DrillPrescriptionDetailView.as_view(), name="economy-improvementz-drill-complete"),
    path("improvementz/groups/", AccountabilityGroupListView.as_view(), name="economy-improvementz-groups"),
    path("improvementz/groups/<int:group_id>/", AccountabilityGroupDetailView.as_view(), name="economy-improvementz-group-detail"),
    # BeatZ — Path 4 beat/stem licensing (producers sell, buyers license)
    path("beatz/", BeatListView.as_view(), name="economy-beatz"),
    path("beatz/<int:beat_id>/", BeatDetailView.as_view(), name="economy-beatz-detail"),
    path("beatz/<int:beat_id>/purchase/", BeatPurchaseView.as_view(), name="economy-beatz-purchase"),
    path("beatz/purchases/<int:purchase_id>/report-usage/", BeatUsageReportView.as_view(), name="economy-beatz-report-usage"),
    path("beatz/earnings/", BeatEarningsView.as_view(), name="economy-beatz-earnings"),
    path("beatz/public/", BeatPublicView.as_view(), name="economy-beatz-public"),
    path("beatz/purchases/", BeatLicensesView.as_view(), name="economy-beatz-licenses"),
    path("beatz/offers/", BeatOffersView.as_view(), name="economy-beatz-offers"),
    path("beatz/offers/<int:offer_id>/", BeatOffersView.as_view(), name="economy-beatz-offer-answer"),
    path("beatz/<int:beat_id>/offer/", BeatOfferView.as_view(), name="economy-beatz-offer"),
    path("beatz/<int:beat_id>/save/", BeatSaveView.as_view(), name="economy-beatz-save"),
    path("beatz/<int:beat_id>/files/", BeatFilesView.as_view(), name="economy-beatz-files"),
    path("beatz/<int:beat_id>/files/<slug:kind>/", BeatFilesView.as_view(), name="economy-beatz-file"),
    path("beatz/hear/<int:pk>/<str:filename>", BeatHearView.as_view(), name="economy-beatz-hear"),
    path("beatz/take/<str:token>/", BeatTakeView.as_view(), name="economy-beatz-take"),
    path("beatz/my-beats/", ProducerBeatsView.as_view(), name="economy-beatz-my-beats"),
    # SondayZ — Path 5 Kanban board for creative project management (Premium-only)
    path("sonday/", SondayBoardViewSet.as_view({"get": "list", "post": "create"}), name="economy-sonday-boards"),
    path("sonday/<int:id>/", SondayBoardViewSet.as_view({"get": "retrieve", "patch": "partial_update", "put": "update", "delete": "destroy"}), name="economy-sonday-board"),
    path("sonday/<int:id>/add_column/", SondayBoardViewSet.as_view({"post": "add_column"}), name="economy-sonday-add-column"),
    path("sonday/<int:id>/invite_user/", SondayBoardViewSet.as_view({"post": "invite_user"}), name="economy-sonday-invite-user"),
    path("sonday/<int:id>/permissions/", SondayBoardViewSet.as_view({"get": "permissions"}), name="economy-sonday-permissions"),
    path("sonday/<int:id>/automations/", SondayAutomationsView.as_view(), name="economy-sonday-automations"),
    path("sonday/<int:id>/automations/<int:rid>/", SondayAutomationDetailView.as_view(), name="economy-sonday-automation"),
    path("sonday/<int:id>/fields/", SondayFieldsView.as_view(), name="economy-sonday-fields"),
    path("sonday/<int:id>/fields/<int:fid>/", SondayFieldDetailView.as_view(), name="economy-sonday-field"),
    path("sonday/<int:id>/forms/", SondayFormsView.as_view(), name="economy-sonday-forms"),
    path("sonday/<int:id>/forms/<int:fid>/", SondayFormDetailView.as_view(), name="economy-sonday-form"),
    path("sonday/<int:id>/dashboard/", SondayDashboardView.as_view(), name="economy-sonday-dashboard"),
    path("sonday/forms/<str:token>/", SondayFormFillView.as_view(), name="economy-sonday-form-fill"),
    path("sonday/cards/<int:id>/comments/", SondayCommentsView.as_view(), name="economy-sonday-comments"),
    path("sonday/cards/<int:id>/comments/<int:cid>/", SondayCommentDetailView.as_view(), name="economy-sonday-comment"),
    path("sonday/meta/", SondayMetaView.as_view({"get": "retrieve"}), name="economy-sonday-meta"),
    path("sonday/<int:id>/columns/<int:column_id>/", SondayBoardViewSet.as_view({"patch": "column", "delete": "column"}), name="economy-sonday-column"),
    path("sonday/<int:id>/members/<int:user_id>/", SondayBoardViewSet.as_view({"delete": "remove_user"}), name="economy-sonday-remove-user"),
    path("sonday/cards/", SondayCardViewSet.as_view({"get": "list", "post": "create"}), name="economy-sonday-cards"),
    path("sonday/cards/<int:id>/", SondayCardViewSet.as_view({"get": "retrieve", "patch": "partial_update", "put": "update", "delete": "destroy"}), name="economy-sonday-card"),
    path("sonday/cards/<int:id>/move/", SondayCardViewSet.as_view({"post": "move"}), name="economy-sonday-card-move"),
]
