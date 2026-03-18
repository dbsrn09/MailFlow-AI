from django.db import models
from django.contrib.auth import get_user_model


class EmailMessage(models.Model):
    provider = models.CharField(max_length=64, default="gmail")
    provider_message_id = models.CharField(max_length=255, unique=True)
    thread_id = models.CharField(max_length=255, blank=True, default="")

    from_email = models.EmailField(blank=True, default="")
    to_emails = models.JSONField(default=list)
    cc_emails = models.JSONField(default=list)
    subject = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)

    raw_headers = models.JSONField(default=dict)
    raw_body = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.provider}:{self.provider_message_id}"


class AnalysisStatus(models.TextChoices):
    PENDING_REVIEW = "PENDING_REVIEW"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    IGNORED = "IGNORED"


class EmailAnalysis(models.Model):
    message = models.ForeignKey(EmailMessage, on_delete=models.CASCADE, related_name="analyses")

    industry = models.CharField(max_length=128, blank=True, default="")
    intent = models.CharField(max_length=128, blank=True, default="")
    confidence = models.FloatField(default=0.0)

    extracted_data = models.JSONField(default=dict)
    action_results = models.JSONField(default=list)
    validation_errors = models.JSONField(default=list)
    status = models.CharField(max_length=32, choices=AnalysisStatus.choices, default=AnalysisStatus.PENDING_REVIEW)

    model_name = models.CharField(max_length=128, blank=True, default="")
    prompt_version = models.CharField(max_length=64, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"analysis:{self.id} msg:{self.message_id}"


class SubscriptionPlan(models.TextChoices):
    FREE = "FREE"
    PRO = "PRO"
    BUSINESS = "BUSINESS"


class Subscription(models.Model):
    user_key = models.CharField(max_length=128, unique=True)
    plan = models.CharField(max_length=16, choices=SubscriptionPlan.choices, default=SubscriptionPlan.FREE)
    is_active = models.BooleanField(default=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.user_key}:{self.plan}"


class ApiQuota(models.Model):
    plan = models.CharField(max_length=16, choices=SubscriptionPlan.choices, unique=True)
    monthly_email_limit = models.IntegerField(default=50)
    monthly_llm_token_limit = models.IntegerField(default=50_000)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"quota:{self.plan}"


class UsageLog(models.Model):
    user_key = models.CharField(max_length=128)
    message = models.ForeignKey(EmailMessage, null=True, blank=True, on_delete=models.SET_NULL)
    event_type = models.CharField(max_length=64, default="analysis")
    model_tier = models.CharField(max_length=32, default="mini")
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
    cost_usd_micros = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user_key", "created_at"]),
        ]


class FinalStateSummary(models.Model):
    user_key = models.CharField(max_length=128)
    entity_type = models.CharField(max_length=64)
    entity_key = models.CharField(max_length=128)
    summary = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user_key", "entity_type", "entity_key")]
        indexes = [
            models.Index(fields=["user_key", "entity_type", "entity_key"]),
        ]


class LLMCache(models.Model):
    cache_key = models.CharField(max_length=128, unique=True)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["expires_at"]),
        ]


class UserProfile(models.Model):
    user = models.OneToOneField(get_user_model(), on_delete=models.CASCADE, related_name="mailflow_profile")
    business_domain = models.CharField(max_length=128, blank=True, default="")
    gmail_fullsync_query = models.TextField(blank=True, default="")
    gmail_fullsync_label_ids = models.JSONField(default=list)
    whitelist_sender_domains = models.JSONField(default=list)
    blacklist_keywords = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"profile:{self.user_id}"


class GoogleCredential(models.Model):
    user = models.OneToOneField(get_user_model(), on_delete=models.CASCADE, related_name="google_credential")
    google_email = models.EmailField(blank=True, default="")
    scopes = models.JSONField(default=list)
    refresh_token_encrypted = models.TextField()
    token_uri = models.CharField(max_length=255, default="https://oauth2.googleapis.com/token")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"google:{self.user_id}"


class GmailSyncState(models.Model):
    google_email = models.EmailField(unique=True)
    last_history_id = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"sync:{self.google_email}:{self.last_history_id}"

