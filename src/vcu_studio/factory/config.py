"""Settings of the film factory (`factory:` in config.yaml)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class FactoryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_episode: int = Field(426, ge=1)  # produce up to this episode
    local: bool = True  # use the local GPU
    colab: bool = True  # use one Colab GPU session in parallel
    colab_gpu: str = "A100"
    colab_session: str = "vcu-a100"  # one long-lived session shared by all episodes
    drive_dir: str = ""  # finished episodes are copied to <drive_dir>/season_NN/episode_NNN.mp4 (empty = no copy)
    review_boards: bool = False  # True: a storyboard waits for `vcu factory approve N` before it is rendered
    board_ahead: int = Field(2, ge=1)  # storyboards waiting for a render at most
    comfyui_url: str = "http://127.0.0.1:8188"  # the local ComfyUI the GPU lane needs; started again if it is down
    story_refresh_sec: float = (
        300.0  # fetch the stories branch this often; a new commit rebuilds the scripts not yet drawn
    )
    preflight_ahead: int = Field(40, ge=1)  # check this many episodes ahead, from the first not committed
    preflight_every_sec: float = 1800.0
    preflight_hold_ahead: int = Field(
        6, ge=0
    )  # an episode this close to its turn with a finding is held, no GPU is spent on it
    alert_webhook: str = ""  # POST {text, kind} here for every alert (empty: alerts stay in data/factory_alerts.jsonl)
    review_wait_sec: float = Field(
        900.0, ge=0
    )  # with review_boards on, a storyboard nobody reviewed for this long is rendered anyway
    colab_idle_close_sec: float = Field(
        900.0, ge=0
    )  # close an unused Colab session after this long (0 = keep it); it is rented again when needed
    colab_fallback: list[str] = Field(
        default_factory=list
    )  # GPUs to try, in order, when colab_gpu cannot be had (503): e.g. ["L4", "T4"]
    colab_daily_budget: float = Field(0.0, ge=0)  # compute units the Colab lane may spend per day (0 = no limit)
    colab_max_session_hours: float = Field(
        22.0, ge=0
    )  # Colab ends a session after ~24 h: between two jobs, one older than this is closed and rented anew (0 = never)
    tick_sec: float = 15.0
    settle_sec: float = 120.0  # a video counts as finished once untouched for this long
    retry_sec: float = 300.0
    max_tries: int = Field(3, ge=1)  # failed attempts of one task before the episode is held for a person
    colab_min_balance: float = Field(
        40.0, ge=0
    )  # below this many compute units the Colab lane stops and the session is closed
    keepalive_sec: float = 240.0
    tiktok_auto: bool = False  # post every committed episode to TikTok (in story order), caption taken from its script
    tiktok_public: bool = False  # explicit: post public; False = private. The AI-generated label is always on
    tiktok_from: int = Field(1, ge=1)  # first episode to post
    tiktok_daily_max: int = Field(3, ge=1)  # posts per 24 hours (a flood of posts gets an account limited)
    qc_max_problem_clips: int = Field(0, ge=0)  # clips QC marks as broken; more than this holds the episode
    qc_max_warning_clips: int = Field(3, ge=0)  # clips QC wants a person to open; more than this holds the episode
