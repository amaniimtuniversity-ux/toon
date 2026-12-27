"""Typer command-line interface with lazy infrastructure imports."""

from __future__ import annotations

import getpass
import json
import os
import sys
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, NoReturn

import typer

app = typer.Typer(
    name="toonforge", help="ToonForge cartoon studio foundation", no_args_is_help=True
)
user_app = typer.Typer(help="Accounts and sessions")
keys_app = typer.Typer(help="Per-user provider secrets")
series_app = typer.Typer(help="Series Memory")
character_app = typer.Typer(help="Characters")
location_app = typer.Typer(help="Locations")
prop_app = typer.Typer(help="Props")
voice_app = typer.Typer(help="Voice profiles and auditions")
fx_app = typer.Typer(help="Audio and visual effects")
episode_app = typer.Typer(help="Episodes and jobs")
providers_app = typer.Typer(help="Provider inspection")
config_app = typer.Typer(help="Configuration")
schema_app = typer.Typer(help="Domain schemas")
cache_app = typer.Typer(help="Content-addressed cache")
app.add_typer(user_app, name="user")
app.add_typer(keys_app, name="keys")
app.add_typer(series_app, name="series")
app.add_typer(character_app, name="character")
app.add_typer(location_app, name="location")
app.add_typer(prop_app, name="prop")
app.add_typer(voice_app, name="voice")
app.add_typer(fx_app, name="fx")
app.add_typer(episode_app, name="episode")
app.add_typer(providers_app, name="providers")
app.add_typer(config_app, name="config")
app.add_typer(schema_app, name="schema")
app.add_typer(cache_app, name="cache")


def _workspace(ctx: typer.Context) -> Path:
    return Path(ctx.obj["workspace"]).expanduser().resolve()


def _emit(ctx: typer.Context, value: Any) -> None:
    if ctx.obj.get("json"):
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        elif hasattr(value, "as_dict"):
            value = value.as_dict()
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    elif isinstance(value, str):
        typer.echo(value)
    else:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _fail(message: str, code: int = 1) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code)


def _service(ctx: typer.Context, name: str, factory: Any) -> Any:
    services = ctx.obj.setdefault("services", {})
    if name not in services:
        services[name] = factory()
    return services[name]


def _accounts(ctx: typer.Context) -> Any:
    from toonforge.accounts.service import AccountService
    from toonforge.storage.workspace import Workspace

    return _service(ctx, "accounts", lambda: AccountService(Workspace(_workspace(ctx))))


def _repository(ctx: typer.Context) -> Any:
    from toonforge.library.repository import LibraryRepository
    from toonforge.storage.workspace import Workspace

    return _service(ctx, "repository", lambda: LibraryRepository(Workspace(_workspace(ctx))))


def _registry(ctx: typer.Context) -> Any:
    from toonforge.providers.mock import build_mock_registry
    from toonforge.providers.registry import ProviderRegistry

    def build() -> Any:
        "Execute the build CLI command."
        registry = ProviderRegistry()
        build_mock_registry(registry)
        return registry

    return _service(ctx, "registry", build)


def _session_store(ctx: typer.Context) -> Any:
    from toonforge.accounts.session_store import SessionStore
    from toonforge.storage.workspace import Workspace

    return _service(ctx, "session_store", lambda: SessionStore(Workspace(_workspace(ctx))))


def _current_user(ctx: typer.Context) -> Any:
    accounts = _accounts(ctx)
    store = _session_store(ctx)
    if store.path.exists():
        try:
            return accounts.whoami(store.load())
        except Exception:
            store.clear()
    return accounts.get_or_create_solo_user()


def _save_session(ctx: typer.Context, token: str) -> None:
    _session_store(ctx).save(token)


def _password(stdin: bool, prompt: str = "Password: ") -> str:
    if stdin:
        return sys.stdin.read().rstrip("\r\n")
    return getpass.getpass(prompt)


def _secret(stdin: bool, prompt: str = "Provider secret: ") -> str:
    return _password(stdin, prompt)


def _engine(ctx: typer.Context) -> Any:
    from toonforge.jobs.engine import JobEngine
    from toonforge.jobs.episode import build_mock_episode_pipeline
    from toonforge.storage.workspace import Workspace

    def build() -> Any:
        "Execute the build CLI command."
        workspace = Workspace(_workspace(ctx))
        repository = _repository(ctx)
        budget = ctx.obj["config"].jobs.default_time_budget_seconds
        engine = JobEngine(
            workspace, repository, _registry(ctx), default_time_budget_seconds=budget
        )
        engine.register_pipeline(build_mock_episode_pipeline(workspace, repository, _registry(ctx)))
        return engine

    return _service(ctx, "engine", build)


def _json_value(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return _json_value(asdict(value))
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    return value


@app.callback()
def main(
    ctx: typer.Context,
    workspace: Path = typer.Option(None, "--workspace", "-w", help="Workspace root"),
    config_path: Path = typer.Option(None, "--config", "-c", help="YAML configuration file"),
    profile: str = typer.Option(None, "--profile", "-p", help="Hardware/config profile"),
    hardware_profile: str = typer.Option(
        None, "--hardware-profile", help="Override the selected hardware profile"
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON"),
    debug: bool = typer.Option(False, "--debug", help="Enable debug logging"),
) -> None:
    """ToonForge foundation CLI."""
    from toonforge.config.loader import ConfigLoader

    del debug
    cli_overrides: dict[str, Any] = {}
    if workspace is not None:
        cli_overrides["workspace"] = str(workspace)
    if hardware_profile is not None:
        cli_overrides["hardware_profile"] = hardware_profile
    try:
        config = ConfigLoader().load(
            config_path=config_path,
            profile=profile,
            environ=os.environ,
            cli_overrides=cli_overrides,
        )
    except ValueError as exc:
        _fail(str(exc))
    selected_workspace = workspace or (
        Path(config.workspace)
        if config.workspace
        else Path(os.environ.get("TOONFORGE_WORKSPACE", Path.home() / ".toonforge"))
    )
    ctx.obj = {
        "workspace": selected_workspace,
        "json": json_output,
        "config": config,
        "config_path": config_path,
        "profile": profile,
    }


@app.command()
def doctor(
    ctx: typer.Context, check_internet: bool = typer.Option(True, "--internet/--no-internet")
) -> None:
    """Check environment, hardware, disk, network, and FFmpeg."""
    from toonforge.env.doctor import run_doctor
    from toonforge.env.hardware import EnvironmentDetector

    hardware = EnvironmentDetector().detect(check_internet=check_internet)
    checks = run_doctor(hardware)
    if ctx.obj["json"]:
        _emit(ctx, {"hardware": hardware.__dict__, "checks": [check.as_dict() for check in checks]})
        return
    typer.echo(f"Environment: {hardware.environment} | profile: {hardware.profile.value}")
    for check in checks:
        suffix = f" | Fix: {check.fix}" if check.fix else ""
        typer.echo(f"[{check.status}] {check.name}: {check.detail}{suffix}")


@providers_app.command("list")
def providers_list(ctx: typer.Context) -> None:
    "Execute the providers list CLI command."
    _emit(ctx, [_json_value(spec) for spec in _registry(ctx).list()])


@providers_app.command("explain")
def providers_explain(ctx: typer.Context, capability: str) -> None:
    "Execute the providers explain CLI command."
    from toonforge.core.models import Capability
    from toonforge.env.hardware import EnvironmentDetector
    from toonforge.providers.resolver import ProviderResolver

    try:
        cap = Capability(capability)
    except ValueError:
        _fail(f"Unknown capability: {capability}")
    from toonforge.accounts.secret_sources import build_secret_source_chain

    user = _current_user(ctx)
    hardware = EnvironmentDetector().detect(check_internet=False)
    hosted_secrets = build_secret_source_chain(environment=hardware.environment)
    account = _accounts(ctx)
    resolver = ProviderResolver(
        _registry(ctx),
        hardware,
        secret_getter=lambda provider: account.provider_secret(user.id, provider)
        or hosted_secrets.get(provider),
    )
    config = ctx.obj.get("config")
    preferences = config.provider_preferences(cap) if config is not None else []
    resolution = resolver.resolve(cap, preferences=preferences)
    _emit(
        ctx,
        {
            "explanation": resolution.explanation,
            "resolution": _json_value(resolution),
        },
    )


@providers_app.command("test")
def providers_test(
    ctx: typer.Context,
    capability: str | None = typer.Argument(None),
    capability_option: str | None = typer.Option(None, "--capability"),
) -> None:
    "Execute the providers test CLI command."
    from toonforge.core.models import Capability

    selected_capability = capability_option or capability or "text"
    try:
        cap = Capability(selected_capability)
    except ValueError:
        _fail(f"Unknown capability: {capability}")
    mapping = {
        Capability.TEXT: "mock-text",
        Capability.TTS: "mock-tts",
        Capability.VOICE_DESIGN: "mock-voice-design",
        Capability.VOICE_CATALOG: "mock-voice-catalog",
        Capability.IMAGE: "mock-image",
        Capability.VIDEO: "mock-video",
        Capability.MUSIC: "mock-music",
        Capability.SFX: "mock-sfx",
        Capability.TRANSCRIBE: "mock-transcribe",
        Capability.ALIGN: "mock-align",
        Capability.EMBED: "mock-embed",
    }
    provider = _registry(ctx).get(mapping[cap])
    target = _workspace(ctx) / "cache" / "provider-test"
    if cap == Capability.TEXT:
        result = provider.generate_text(
            "test",
            {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
        )
    elif cap == Capability.VOICE_CATALOG:
        result = provider.list_voices()
    elif cap == Capability.EMBED:
        result = provider.embed(["test"])
    elif cap == Capability.TRANSCRIBE:
        result = "transcribe requires an input WAV; use the contract tests"
    elif cap == Capability.ALIGN:
        result = "align requires an input WAV; use the contract tests"
    elif cap == Capability.VOICE_DESIGN:
        result = provider.design("test", count=1)
    else:
        suffix = (
            ".png" if cap == Capability.IMAGE else ".mp4" if cap == Capability.VIDEO else ".wav"
        )
        output = target / f"test{suffix}"
        if cap == Capability.TTS:
            from toonforge.core.models import VoiceProfile

            result = provider.synthesize(
                "test", VoiceProfile(id="test", series_id="test", name="Test"), output
            )
        else:
            result = (
                provider.generate("test", output, duration=0.2)
                if cap in {Capability.VIDEO, Capability.MUSIC, Capability.SFX}
                else provider.generate("test", output)
            )
    _emit(ctx, {"capability": cap.value, "provider": mapping[cap], "result": _json_value(result)})


@config_app.command("show")
def config_show(ctx: typer.Context) -> None:
    "Execute the config show CLI command."
    from toonforge.config.loader import ConfigLoader
    from toonforge.config.secrets import redact

    config = ctx.obj.get("config")
    if config is None:
        try:
            config = ConfigLoader().load()
        except ValueError as exc:
            _fail(str(exc))
    _emit(ctx, redact(config.model_dump(mode="json")))


@config_app.command("validate")
def config_validate(ctx: typer.Context) -> None:
    "Execute the config validate CLI command."
    from toonforge.config.loader import ConfigLoader

    if ctx.obj.get("config") is None:
        try:
            ConfigLoader().load()
        except ValueError as exc:
            _fail(str(exc))
    _emit(ctx, "Configuration is valid")


@schema_app.command("export")
def schema_export(ctx: typer.Context, output: Path = typer.Option(None, "--output", "-o")) -> None:
    "Execute the schema export CLI command."
    from toonforge.core import models

    domain = {
        name: value.model_json_schema()
        for name, value in vars(models).items()
        if isinstance(value, type)
        and issubclass(value, models.DomainModel)
        and value is not models.DomainModel
    }
    payload = {"$schema": "https://json-schema.org/draft/2020-12/schema", "models": domain}
    if output:
        from toonforge.storage.atomic import atomic_write_json

        atomic_write_json(output, payload)
    _emit(ctx, payload if not output else f"Wrote {output}")


@user_app.command("register")
def user_register(
    ctx: typer.Context,
    userid: str,
    password_stdin: bool = typer.Option(False, "--password-stdin", hidden=True),
) -> None:
    "Execute the user register CLI command."
    try:
        user = _accounts(ctx).register(userid, _password(password_stdin))
        token = _accounts(ctx).create_session(user.id)
    except Exception as exc:
        _fail(str(exc))
    _save_session(ctx, token)
    _emit(ctx, {"id": user.id, "userid": user.userid_display, "session_saved": True})


@user_app.command("login")
def user_login(
    ctx: typer.Context,
    userid: str,
    password_stdin: bool = typer.Option(False, "--password-stdin", hidden=True),
) -> None:
    "Execute the user login CLI command."
    try:
        token = _accounts(ctx).login(userid, _password(password_stdin))
    except Exception as exc:
        _fail(str(exc))
    _save_session(ctx, token)
    _emit(ctx, "Logged in")


@user_app.command("logout")
def user_logout(ctx: typer.Context) -> None:
    "Execute the user logout CLI command."
    store = _session_store(ctx)
    if store.path.exists():
        _accounts(ctx).logout(store.load())
        store.clear()
    _emit(ctx, "Logged out")


@user_app.command("whoami")
def user_whoami(ctx: typer.Context) -> None:
    "Execute the user whoami CLI command."
    user = _current_user(ctx)
    _emit(ctx, {"id": user.id, "userid": user.userid_display, "solo": user.is_solo})


@user_app.command("passwd")
def user_passwd(ctx: typer.Context) -> None:
    "Execute the user passwd CLI command."
    store = _session_store(ctx)
    if not store.path.exists():
        _fail("Login required")
    try:
        _accounts(ctx).change_password(
            store.load(),
            getpass.getpass("Current password: "),
            getpass.getpass("New password: "),
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, "Password changed")


@user_app.command("delete")
def user_delete(ctx: typer.Context, export: Path = typer.Option(None, "--export")) -> None:
    "Execute the user delete CLI command."
    store = _session_store(ctx)
    if not store.path.exists():
        _fail("Login required")
    try:
        _accounts(ctx).delete_user(store.load(), export)
    except Exception as exc:
        _fail(str(exc))
    store.clear()
    _emit(ctx, "Account deleted")


@keys_app.command("set")
def keys_set(
    ctx: typer.Context,
    provider: str,
    secret_stdin: bool = typer.Option(False, "--secret-stdin", hidden=True),
) -> None:
    "Execute the keys set CLI command."
    try:
        user = _current_user(ctx)
        _accounts(ctx).vault.set(user.id, provider, _secret(secret_stdin))
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, {"provider": provider.upper(), "stored": True})


@keys_app.command("list")
def keys_list(ctx: typer.Context) -> None:
    "Execute the keys list CLI command."
    _emit(ctx, _accounts(ctx).vault.list(_current_user(ctx).id))


@keys_app.command("remove")
def keys_remove(ctx: typer.Context, provider: str) -> None:
    "Execute the keys remove CLI command."
    removed = _accounts(ctx).vault.remove(_current_user(ctx).id, provider)
    _emit(ctx, {"provider": provider.upper(), "removed": removed})


@series_app.command("create")
def series_create(
    ctx: typer.Context,
    name: str,
    logline: str = "",
    genre: str = "family adventure",
    language: list[str] = typer.Option(["en"]),
) -> None:
    "Execute the series create CLI command."
    from toonforge.core.models import SeriesBible

    user = _current_user(ctx)
    try:
        series = _repository(ctx).create_series(
            user.id,
            name,
            SeriesBible(title=name, logline=logline, genre=genre, default_languages=language),
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(series))


@series_app.command("list")
def series_list(ctx: typer.Context) -> None:
    "Execute the series list CLI command."
    _emit(ctx, [_json_value(item) for item in _repository(ctx).list_series(_current_user(ctx).id)])


@series_app.command("show")
def series_show(ctx: typer.Context, reference: str) -> None:
    "Execute the series show CLI command."
    try:
        _emit(ctx, _json_value(_repository(ctx).get_series(_current_user(ctx).id, reference)))
    except Exception as exc:
        _fail(str(exc))


@series_app.command("export")
def series_export(
    ctx: typer.Context, reference: str, output: Path = typer.Option(..., "--output", "-o")
) -> None:
    "Execute the series export CLI command."
    from toonforge.library.bundle import SeriesBundleService

    try:
        path = SeriesBundleService(_repository(ctx)).export(
            _current_user(ctx).id, reference, output
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, f"Wrote {path}")


@series_app.command("import")
def series_import(ctx: typer.Context, source: Path) -> None:
    "Execute the series import CLI command."
    from toonforge.library.bundle import SeriesBundleService

    try:
        series = SeriesBundleService(_repository(ctx)).import_bundle(_current_user(ctx).id, source)
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(series))


@series_app.command("edit")
def series_edit(
    ctx: typer.Context,
    reference: str,
    name: str | None = None,
    logline: str | None = None,
    genre: str | None = None,
    tone: str | None = None,
) -> None:
    """Edit the series bible and create a new persistent revision."""
    try:
        current = _repository(ctx).get_series(_current_user(ctx).id, reference)
        bible_changes = {
            key: value
            for key, value in {"logline": logline, "genre": genre, "tone": tone}.items()
            if value is not None
        }
        changes: dict[str, Any] = {}
        if name is not None:
            changes["name"] = name
        if bible_changes:
            changes["bible"] = current.bible.model_copy(update=bible_changes)
        if not changes:
            _fail("Provide at least one series field to edit")
        _emit(
            ctx,
            _json_value(_repository(ctx).update_series(_current_user(ctx).id, reference, changes)),
        )
    except Exception as exc:
        _fail(str(exc))


@series_app.command("history")
def series_history(ctx: typer.Context, reference: str) -> None:
    "Execute the series history CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).series_history(_current_user(ctx).id, reference)
        ],
    )


@series_app.command("diff")
def series_diff(ctx: typer.Context, reference: str, from_version: int, to_version: int) -> None:
    "Execute the series diff CLI command."
    _emit(
        ctx,
        _repository(ctx).diff_series(_current_user(ctx).id, reference, from_version, to_version),
    )


@series_app.command("rollback")
def series_rollback(ctx: typer.Context, reference: str, version: int) -> None:
    "Execute the series rollback CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).rollback_series(_current_user(ctx).id, reference, version)
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@character_app.command("add")
def character_add(
    ctx: typer.Context,
    series: str,
    name: str,
    alias: list[str] = typer.Option([]),
    role: str = "supporting",
    age_group: str = "adult",
    gender: str = "unspecified",
    language: list[str] = typer.Option(["en"]),
    traits: list[str] = typer.Option([]),
    visual_description: str = "",
) -> None:
    "Execute the character add CLI command."
    try:
        user = _current_user(ctx)
        result = _repository(ctx).add_character(
            user.id,
            series,
            name,
            aliases=alias,
            role=role,
            age_group=age_group,
            gender=gender,
            languages=language,
            personality_traits=traits,
            visual_description=visual_description,
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(result))


@character_app.command("edit")
def character_edit(
    ctx: typer.Context,
    series: str,
    character: str,
    name: str | None = None,
    visual_description: str | None = None,
    voice_profile: str | None = None,
) -> None:
    "Execute the character edit CLI command."
    changes = {
        key: value
        for key, value in {
            "name": name,
            "visual_description": visual_description,
            "voice_profile_id": voice_profile,
        }.items()
        if value is not None
    }
    if name:
        from toonforge.library.repository import normalize_name

        changes["normalized_name"] = normalize_name(name)
    try:
        result = _repository(ctx).update_character(
            _current_user(ctx).id, series, character, changes
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(result))


@character_app.command("list")
def character_list(ctx: typer.Context, series: str) -> None:
    "Execute the character list CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).list_characters(_current_user(ctx).id, series)
        ],
    )


@character_app.command("show")
def character_show(ctx: typer.Context, series: str, character: str) -> None:
    "Execute the character show CLI command."
    try:
        _emit(
            ctx,
            _json_value(_repository(ctx).get_character(_current_user(ctx).id, series, character)),
        )
    except Exception as exc:
        _fail(str(exc))


@character_app.command("history")
def character_history(ctx: typer.Context, series: str, character: str) -> None:
    "Execute the character history CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).character_history(_current_user(ctx).id, series, character)
        ],
    )


@character_app.command("rollback")
def character_rollback(ctx: typer.Context, series: str, character: str, version: int) -> None:
    "Execute the character rollback CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).rollback_character(
                    _current_user(ctx).id, series, character, version
                )
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@character_app.command("remove")
def character_remove(ctx: typer.Context, series: str, character: str) -> None:
    "Execute the character remove CLI command."
    _repository(ctx).remove_character(_current_user(ctx).id, series, character)
    _emit(ctx, "Character removed")


@location_app.command("add")
def location_add(
    ctx: typer.Context,
    series: str,
    name: str,
    alias: list[str] = typer.Option([]),
    description: str = "",
) -> None:
    "Execute the location add CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).add_location(
                    _current_user(ctx).id,
                    series,
                    name,
                    aliases=alias,
                    description=description,
                )
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@location_app.command("list")
def location_list(ctx: typer.Context, series: str) -> None:
    "Execute the location list CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).list_locations(_current_user(ctx).id, series)
        ],
    )


@location_app.command("show")
def location_show(ctx: typer.Context, series: str, location: str) -> None:
    "Execute the location show CLI command."
    try:
        _emit(
            ctx,
            _json_value(_repository(ctx).get_location(_current_user(ctx).id, series, location)),
        )
    except Exception as exc:
        _fail(str(exc))


@location_app.command("edit")
def location_edit(
    ctx: typer.Context,
    series: str,
    location: str,
    name: str | None = None,
    description: str | None = None,
) -> None:
    "Execute the location edit CLI command."
    changes = {
        key: value
        for key, value in {"name": name, "description": description}.items()
        if value is not None
    }
    if not changes:
        _fail("Provide a name or description to edit")
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).update_location(_current_user(ctx).id, series, location, changes)
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@location_app.command("history")
def location_history(ctx: typer.Context, series: str, location: str) -> None:
    "Execute the location history CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).location_history(_current_user(ctx).id, series, location)
        ],
    )


@location_app.command("rollback")
def location_rollback(ctx: typer.Context, series: str, location: str, version: int) -> None:
    "Execute the location rollback CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).rollback_location(_current_user(ctx).id, series, location, version)
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@prop_app.command("add")
def prop_add(
    ctx: typer.Context,
    series: str,
    name: str,
    alias: list[str] = typer.Option([]),
    description: str = "",
) -> None:
    "Execute the prop add CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).add_prop(
                    _current_user(ctx).id,
                    series,
                    name,
                    aliases=alias,
                    description=description,
                )
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@prop_app.command("list")
def prop_list(ctx: typer.Context, series: str) -> None:
    "Execute the prop list CLI command."
    _emit(
        ctx,
        [_json_value(item) for item in _repository(ctx).list_props(_current_user(ctx).id, series)],
    )


@prop_app.command("show")
def prop_show(ctx: typer.Context, series: str, prop: str) -> None:
    "Execute the prop show CLI command."
    try:
        _emit(
            ctx,
            _json_value(_repository(ctx).get_prop(_current_user(ctx).id, series, prop)),
        )
    except Exception as exc:
        _fail(str(exc))


@prop_app.command("edit")
def prop_edit(
    ctx: typer.Context,
    series: str,
    prop: str,
    name: str | None = None,
    description: str | None = None,
) -> None:
    "Execute the prop edit CLI command."
    changes = {
        key: value
        for key, value in {"name": name, "description": description}.items()
        if value is not None
    }
    if not changes:
        _fail("Provide a name or description to edit")
    try:
        _emit(
            ctx,
            _json_value(_repository(ctx).update_prop(_current_user(ctx).id, series, prop, changes)),
        )
    except Exception as exc:
        _fail(str(exc))


@prop_app.command("history")
def prop_history(ctx: typer.Context, series: str, prop: str) -> None:
    "Execute the prop history CLI command."
    _emit(
        ctx,
        [
            _json_value(item)
            for item in _repository(ctx).prop_history(_current_user(ctx).id, series, prop)
        ],
    )


@prop_app.command("rollback")
def prop_rollback(ctx: typer.Context, series: str, prop: str, version: int) -> None:
    "Execute the prop rollback CLI command."
    try:
        _emit(
            ctx,
            _json_value(
                _repository(ctx).rollback_prop(_current_user(ctx).id, series, prop, version)
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@voice_app.command("suggest")
def voice_suggest(ctx: typer.Context, series: str, character: str, count: int = 3) -> None:
    """Recommend voices from feasible, preference-aware provider catalogs."""
    from toonforge.accounts.secret_sources import build_secret_source_chain
    from toonforge.core.models import Capability
    from toonforge.env.hardware import EnvironmentDetector
    from toonforge.library.voices import VoiceService
    from toonforge.providers.resolver import ProviderResolver

    try:
        user = _current_user(ctx)
        account = _accounts(ctx)
        hardware = EnvironmentDetector().detect(check_internet=False)
        hosted_secrets = build_secret_source_chain(environment=hardware.environment)
        registry = _registry(ctx)
        resolver = ProviderResolver(
            registry,
            hardware,
            secret_getter=lambda provider: account.provider_secret(user.id, provider)
            or hosted_secrets.get(provider),
        )
        config = ctx.obj.get("config")
        preferences = config.provider_preferences(Capability.VOICE_CATALOG) if config else []
        result = VoiceService(_repository(ctx)).suggest_from_providers(
            user.id,
            series,
            character,
            registry,
            resolver,
            count=count,
            preferences=preferences,
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, [_json_value(item) for item in result])


@voice_app.command("design")
def voice_design(
    ctx: typer.Context,
    series: str,
    character: str,
    prompt: str = typer.Option(..., "--prompt"),
) -> None:
    "Execute the voice design CLI command."
    from toonforge.library.voices import VoiceService

    try:
        result = VoiceService(_repository(ctx)).design(
            _current_user(ctx).id,
            series,
            character,
            prompt,
            _registry(ctx).get("mock-voice-design"),
            count=3,
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, [_json_value(item) for item in result])


@voice_app.command("audition")
def voice_audition(ctx: typer.Context, series: str) -> None:
    "Execute the voice audition CLI command."
    from toonforge.library.voices import VoiceService

    _emit(
        ctx,
        [
            _json_value(item)
            for item in VoiceService(_repository(ctx)).list_candidates(
                _current_user(ctx).id, series
            )
        ],
    )


@voice_app.command("choose")
def voice_choose(
    ctx: typer.Context,
    series: str,
    candidate: str,
    effect_preset: str | None = typer.Option(None, "--effect-preset"),
) -> None:
    "Execute the voice choose CLI command."
    from toonforge.library.voices import VoiceService

    try:
        _emit(
            ctx,
            _json_value(
                VoiceService(_repository(ctx)).choose(
                    _current_user(ctx).id,
                    series,
                    candidate,
                    default_effect_chain_id=effect_preset,
                )
            ),
        )
    except Exception as exc:
        _fail(str(exc))


@voice_app.command("list")
def voice_list(ctx: typer.Context, series: str) -> None:
    "Execute the voice list CLI command."
    _emit(
        ctx,
        [_json_value(item) for item in _repository(ctx).list_voices(_current_user(ctx).id, series)],
    )


@voice_app.command("preview")
def voice_preview(
    ctx: typer.Context,
    series: str,
    profile: str,
    output: Path,
    text: str = "This is a voice preview",
) -> None:
    "Execute the voice preview CLI command."
    try:
        user = _current_user(ctx)
        voice = _repository(ctx).get_voice(user.id, series, profile)
        if voice.default_effect_chain_id:
            from toonforge.audio_fx.apply import apply_chain

            preset = _repository(ctx).get_preset(user.id, series, voice.default_effect_chain_id)
            raw_output = output.with_name(f"{output.stem}.raw{output.suffix}")
            _registry(ctx).get("mock-tts").synthesize(text, voice, raw_output)
            destination = apply_chain(raw_output, preset.chain, output)
            raw_output.unlink(missing_ok=True)
        else:
            destination = _registry(ctx).get("mock-tts").synthesize(text, voice, output)
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, f"Wrote {destination}")


@fx_app.command("list")
def fx_list(ctx: typer.Context, series: str | None = None) -> None:
    "Execute the fx list CLI command."
    from toonforge.audio_fx.catalog import builtin_presets

    values = [_json_value(item) for item in builtin_presets()]
    if series:
        values.extend(
            _json_value(item)
            for item in _repository(ctx).list_presets(_current_user(ctx).id, series)
        )
    _emit(ctx, values)


@fx_app.command("create")
def fx_create(
    ctx: typer.Context,
    series: str,
    name: str,
    kind: str = "volume",
    param: list[str] = typer.Option([]),
) -> None:
    "Execute the fx create CLI command."
    from toonforge.core.ids import new_id
    from toonforge.core.models import EffectChain, EffectNode, EffectPreset, EffectType

    parameters: dict[str, Any] = {}
    for item in param:
        if "=" not in item:
            _fail(f"Invalid parameter {item}; expected key=value")
        key, raw = item.split("=", 1)
        try:
            parameters[key] = float(raw) if "." in raw else int(raw)
        except ValueError:
            parameters[key] = raw
    try:
        chain = EffectChain(nodes=[EffectNode(kind=EffectType(kind), parameters=parameters)])
        preset = EffectPreset(
            id=new_id("preset"),
            series_id=_repository(ctx).get_series(_current_user(ctx).id, series).id,
            name=name,
            chain=chain,
        )
        _repository(ctx).add_effect_preset(_current_user(ctx).id, series, preset)
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(preset))


@fx_app.command("edit")
def fx_edit(
    ctx: typer.Context, series: str, preset: str, kind: str, param: list[str] = typer.Option([])
) -> None:
    "Execute the fx edit CLI command."
    from toonforge.core.models import EffectChain, EffectNode, EffectType

    parameters: dict[str, Any] = {}
    for item in param:
        key, raw = item.split("=", 1)
        parameters[key] = float(raw) if "." in raw else int(raw)
    try:
        result = _repository(ctx).update_effect_preset(
            _current_user(ctx).id,
            series,
            preset,
            {
                "chain": EffectChain(
                    nodes=[EffectNode(kind=EffectType(kind), parameters=parameters)]
                ).model_dump(mode="json")
            },
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(result))


@fx_app.command("apply")
def fx_apply(
    ctx: typer.Context,
    input: Path,
    output: Path | None = typer.Argument(None),
    preset: str = typer.Option(..., "--preset"),
    output_option: Path | None = typer.Option(None, "--output", "-o"),
    series: str | None = None,
) -> None:
    "Execute the fx apply CLI command."
    from toonforge.audio_fx.apply import apply_chain
    from toonforge.audio_fx.catalog import get_builtin

    destination = output_option or output
    if destination is None:
        _fail("Provide an output path with --output")
    try:
        if series:
            chain = _repository(ctx).get_preset(_current_user(ctx).id, series, preset).chain
        else:
            chain = get_builtin(preset).chain
        result = apply_chain(input, chain, destination)
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, f"Wrote {result}")


@fx_app.command("from-text")
def fx_from_text(
    ctx: typer.Context, request: str, output: Path | None = None, series: str | None = None
) -> None:
    "Execute the fx from text CLI command."
    from toonforge.audio_fx.compiler import compile_chain
    from toonforge.audio_fx.natural_language import chain_from_natural_language

    try:
        chain = chain_from_natural_language(_registry(ctx).get("mock-text"), request)
        if output:
            # A natural-language effect needs an input for application; report
            # the compiled chain here and use fx apply for real audio.
            _fail(
                "fx from-text with --output requires an input; use fx apply after creating a preset"
            )
        _emit(ctx, {"chain": _json_value(chain), "filtergraph": compile_chain(chain)})
    except Exception as exc:
        _fail(str(exc))


@app.command("resolve")
def resolve_command(
    ctx: typer.Context, text: str, series: str = typer.Option(..., "--series", "-s")
) -> None:
    "Execute the resolve command CLI command."
    from toonforge.library.resolver import EntityResolver

    try:
        result = EntityResolver(_repository(ctx)).resolve(_current_user(ctx).id, series, text)
    except Exception as exc:
        _fail(str(exc))
    _emit(ctx, _json_value(result))


def _episode_new(ctx: typer.Context, series: str, prompt: str, name: str) -> None:
    from toonforge.core.ids import new_id
    from toonforge.core.models import Episode
    from toonforge.library.resolver import EntityResolver

    user = _current_user(ctx)
    resolved = EntityResolver(_repository(ctx)).resolve(user.id, series, prompt)
    context = resolved.context
    if context is None:
        _fail(resolved.message or "Clarification required", 2)
    series_model = _repository(ctx).get_series(user.id, series)
    episode = Episode(
        id=new_id("episode"),
        user_id=user.id,
        series_id=series_model.id,
        name=name or f"Episode {len(_repository(ctx).list_episodes(user.id, series_model.id)) + 1}",
        prompt=prompt,
        resolved_context=context,
        entity_versions=context.pinned_versions,
    )
    _repository(ctx).create_episode(episode)
    job = _engine(ctx).create_job(
        episode.id,
        user.id,
        series_model.id,
        inputs={
            "resolved_context": context.model_dump(mode="json"),
            "prompt": prompt,
            "context_hash": __import__("hashlib").sha256(prompt.encode()).hexdigest(),
        },
    )
    _emit(ctx, {"episode": _json_value(episode), "job_id": job.id})


@episode_app.command("new")
def episode_new(ctx: typer.Context, series: str, prompt: str, name: str = "") -> None:
    "Execute the episode new CLI command."
    _episode_new(ctx, series, prompt, name)


def _episode_run(
    ctx: typer.Context,
    series: str,
    episode: str,
    until: str | None,
    resume: bool,
    use_latest: bool,
) -> None:
    user = _current_user(ctx)
    series_model = _repository(ctx).get_series(user.id, series)
    try:
        job = _engine(ctx).run(
            user.id,
            series_model.id,
            episode,
            until=until,
            resume=resume,
            use_latest=use_latest,
        )
    except Exception as exc:
        _fail(str(exc))
    _emit(
        ctx, {"status": job.status, "stage": job.current_stage, "outputs": _json_value(job.outputs)}
    )


@episode_app.command("run")
def episode_run(
    ctx: typer.Context,
    series: str,
    episode: str,
    until: str | None = None,
    use_latest: bool = typer.Option(False, "--use-latest"),
) -> None:
    "Execute the episode run CLI command."
    _episode_run(ctx, series, episode, until, True, use_latest)


@episode_app.command("resume")
def episode_resume(
    ctx: typer.Context,
    series: str,
    episode: str,
    until: str | None = None,
    use_latest: bool = typer.Option(False, "--use-latest"),
) -> None:
    "Execute the episode resume CLI command."
    _episode_run(ctx, series, episode, until, True, use_latest)


@app.command("run")
def run_command(
    ctx: typer.Context,
    series: str,
    episode: str,
    until: str | None = None,
    use_latest: bool = typer.Option(False, "--use-latest"),
) -> None:
    "Execute the run command CLI command."
    _episode_run(ctx, series, episode, until, True, use_latest)


@app.command("resume")
def resume_command(
    ctx: typer.Context,
    series: str,
    episode: str,
    until: str | None = None,
    use_latest: bool = typer.Option(False, "--use-latest"),
) -> None:
    "Execute the resume command CLI command."
    _episode_run(ctx, series, episode, until, True, use_latest)


@cache_app.command("stats")
def cache_stats(ctx: typer.Context) -> None:
    "Execute the cache stats CLI command."
    from toonforge.storage.cache import ContentAddressedCache
    from toonforge.storage.workspace import Workspace

    _emit(ctx, ContentAddressedCache(Workspace(_workspace(ctx))).stats())


@cache_app.command("clear")
def cache_clear(ctx: typer.Context) -> None:
    "Execute the cache clear CLI command."
    from toonforge.storage.cache import ContentAddressedCache
    from toonforge.storage.workspace import Workspace

    _emit(ctx, {"removed": ContentAddressedCache(Workspace(_workspace(ctx))).clear()})


if __name__ == "__main__":
    app()
