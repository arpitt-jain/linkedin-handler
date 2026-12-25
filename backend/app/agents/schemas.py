from typing import Literal

from pydantic import BaseModel, Field

from app.core.domain import ProvenanceCategory

PostFormatType = Literal[
    "technical",
    "project_launch",
    "case_study",
    "learning",
    "career_update",
    "educational",
    "storytelling",
    "carousel_outline",
]

EngagementKindType = Literal[
    "comment",
    "reply",
    "professional_response",
    "networking_message",
]


class ProfileAuditInput(BaseModel):
    label: str = Field(default="Primary Profile", max_length=120)
    target_role: str = Field(default="", max_length=160)
    headline: str = Field(default="", max_length=300)
    about_text: str = Field(default="", max_length=6000)
    experience_notes: str = Field(default="", max_length=10000)
    education_notes: str = Field(default="", max_length=4000)
    skills: list[str] = Field(default_factory=list, max_length=60)
    featured_notes: str = Field(default="", max_length=4000)
    career_goals: str = Field(default="", max_length=2000)
    verified_project_context: list[str] = Field(default_factory=list, max_length=20)


class SectionScore(BaseModel):
    section: str
    score: int = Field(ge=0, le=100)
    assessment: str


class ProfileAuditOutput(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    section_scores: list[SectionScore] = Field(min_length=1)
    strengths: list[str]
    weaknesses: list[str]
    missing_information: list[str]
    recommendations: list[str]
    improved_headline: str
    improved_about: str
    suggested_skills: list[str]
    provenance_notes: list[str] = Field(default_factory=list)


class ProjectIntelligenceInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=1, max_length=120)
    user_description: str = Field(default="", max_length=6000)
    architecture_notes: str = Field(default="", max_length=10000)
    github_data: dict[str, object] = Field(default_factory=dict)
    portfolio_data: dict[str, str] = Field(default_factory=dict)
    uploaded_doc_text: str = Field(default="", max_length=24000)


class ExtractedEvidenceItem(BaseModel):
    category: Literal["feature", "architecture", "challenge", "achievement", "demo", "progress"]
    claim_text: str = Field(min_length=3, max_length=1000)
    source_reference: str = Field(default="", max_length=500)
    provenance: ProvenanceCategory


class ProjectIntelligenceOutput(BaseModel):
    purpose: str
    technologies: list[str]
    architecture: str
    features: list[str]
    technical_challenges: list[str]
    implementation_decisions: list[str]
    development_status: str
    verifiable_achievements: list[str]
    evidence_items: list[ExtractedEvidenceItem]


class ContentStrategyInput(BaseModel):
    target_audience: str = Field(default="Engineering leaders and peers", max_length=200)
    career_goals: str = Field(default="", max_length=2000)
    skills: list[str] = Field(default_factory=list, max_length=60)
    pillars: list[str] = Field(default_factory=list, max_length=20)
    project_summaries: list[str] = Field(default_factory=list, max_length=20)
    recent_post_titles: list[str] = Field(default_factory=list, max_length=20)
    focus_notes: str = Field(default="", max_length=2000)


class WeeklyStrategyItem(BaseModel):
    day_label: str
    pillar: str
    post_format: PostFormatType
    topic: str
    angle: str
    supporting_project: str = ""
    rationale: str


class ContentStrategyOutput(BaseModel):
    title: str
    summary: str
    weekly_plan: list[WeeklyStrategyItem] = Field(min_length=1, max_length=7)


class PostWriterInput(BaseModel):
    topic: str = Field(min_length=3, max_length=500)
    post_format: PostFormatType = "technical"
    tone: str = Field(default="authentic", max_length=48)
    target_audience: str = Field(default="Software engineers and technical leaders", max_length=200)
    pillar_name: str = Field(default="", max_length=120)
    user_notes: str = Field(default="", max_length=4000)
    project_evidence: list[str] = Field(default_factory=list, max_length=30)
    approved_style_examples: list[str] = Field(default_factory=list, max_length=5)


class PostWriterOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    hooks: list[str] = Field(min_length=2, max_length=5)
    tone: str
    short_version: str = Field(min_length=20)
    long_version: str = Field(min_length=40)
    hashtags: list[str]
    angle_explanation: str
    supporting_evidence: list[str]


class EngagementInput(BaseModel):
    kind: EngagementKindType = "comment"
    source_context: str = Field(min_length=5, max_length=8000)
    user_perspective: str = Field(default="", max_length=2000)
    desired_tone: str = Field(default="thoughtful", max_length=48)
    relevant_project_facts: list[str] = Field(default_factory=list, max_length=15)


class EngagementDraftOption(BaseModel):
    tone: str
    title: str
    body: str
    rationale: str


class EngagementOutput(BaseModel):
    options: list[EngagementDraftOption] = Field(min_length=1, max_length=4)
    safety_note: str


class GrowthMetricEntry(BaseModel):
    post_title: str
    pillar_name: str
    impressions: int
    reactions: int
    comments_count: int
    reposts_count: int
    engagement_rate: float
    followers_count: int | None = None
    profile_views: int | None = None


class GrowthAnalysisInput(BaseModel):
    metrics: list[GrowthMetricEntry] = Field(min_length=1, max_length=100)
    pillar_summary: list[dict[str, object]] = Field(default_factory=list)
    career_goals: str = Field(default="", max_length=2000)


class PillarInsight(BaseModel):
    pillar: str
    observation: str
    recommended_action: str


class GrowthAnalysisOutput(BaseModel):
    summary: str
    best_performing_analysis: str
    pillar_performance: list[PillarInsight]
    insights: list[str]
    recommendations: list[str]
