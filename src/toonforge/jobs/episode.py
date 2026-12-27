"""Deterministic end-to-end mock episode pipeline."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from toonforge.core.models import (
    Asset,
    ContinuityEntry,
    DialogueLine,
    Episode,
    LicenseRecord,
    ProvenanceRecord,
    ResolvedContext,
    Scene,
    Shot,
    VoiceProfile,
)
from toonforge.jobs.context import StageContext
from toonforge.jobs.pipeline import Pipeline, Stage
from toonforge.library.repository import LibraryRepository
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.atomic import atomic_write_bytes
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace


class MockEpisodePipeline:
    """Build the foundation pipeline; real generation stages plug in later."""

    def __init__(
        self, workspace: Workspace, repository: LibraryRepository, registry: ProviderRegistry
    ) -> None:
        self.workspace = workspace
        self.repository = repository
        self.registry = registry

    def pipeline(self) -> Pipeline:
        "Perform the pipeline operation."
        stages = [
            Stage("script", inputs=("resolved_context",), outputs=("script",), handler=self.script),
            Stage(
                "storyboard",
                inputs=("script",),
                outputs=("storyboard",),
                depends_on=("script",),
                handler=self.storyboard,
            ),
            Stage(
                "voices",
                inputs=("storyboard", "resolved_context"),
                outputs=("voice_manifest",),
                depends_on=("storyboard",),
                handler=self.voices,
            ),
            Stage(
                "visuals",
                inputs=("storyboard",),
                outputs=("visual_manifest",),
                depends_on=("storyboard",),
                handler=self.visuals,
            ),
            Stage(
                "animation",
                inputs=("visual_manifest",),
                outputs=("animation_manifest",),
                depends_on=("visuals",),
                handler=self.animation,
            ),
            Stage(
                "edit",
                inputs=("animation_manifest",),
                outputs=("edit",),
                depends_on=("animation",),
                handler=self.edit,
            ),
            Stage(
                "final",
                inputs=("edit", "resolved_context"),
                outputs=("final",),
                depends_on=("edit",),
                handler=self.final,
            ),
        ]
        providers = {
            "script": "mock-text",
            "storyboard": "mock-text",
            "voices": "mock-tts",
            "visuals": "mock-image",
            "animation": "mock-video",
            "edit": "mock-video",
            "final": "mock-video",
        }
        return Pipeline(
            "mock-episode-v1",
            [replace(stage, provider=providers[stage.name]) for stage in stages],
        )

    def _context(self, ctx: StageContext) -> ResolvedContext:
        return ResolvedContext.model_validate(ctx.job.inputs["resolved_context"])

    def _episode(self, ctx: StageContext) -> Episode:
        return self.repository.get_episode(ctx.job.user_id, ctx.job.series_id, ctx.job.episode_id)

    def _record_asset(
        self,
        ctx: StageContext,
        path: Path,
        *,
        kind: str,
        provider: str,
        model: str,
        prompt: str,
        seed: int | None = None,
        media_type: str,
        parameters: dict[str, Any] | None = None,
    ) -> Asset:
        """Persist a generated media asset with conservative license metadata."""
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        license_record = LicenseRecord(
            identifier="unknown",
            name="Mock-generated output; commercial rights require verification",
            commercial_ok=False,
            verification="verify",
            notes="Deterministic local mock output; no third-party model weights are included.",
        )
        provenance = ProvenanceRecord(
            provider=provider,
            model=model,
            model_version=model,
            prompt=prompt,
            seed=seed,
            license=license_record,
            source="local deterministic mock provider",
            parameters={
                "episode_id": ctx.job.episode_id,
                "output": str(path.relative_to(ctx.episode_dir)),
                **(parameters or {}),
            },
        )
        identity = hashlib.sha256(
            json.dumps(
                {
                    "user": ctx.job.user_id,
                    "series": ctx.job.series_id,
                    "episode": ctx.job.episode_id,
                    "kind": kind,
                    "digest": digest,
                    "provider": provider,
                    "model": model,
                    "prompt": prompt,
                    "seed": seed,
                    "output": str(path.relative_to(ctx.episode_dir)),
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:24]
        return AssetStore(self.workspace).save(
            ctx.job.user_id,
            data,
            series_id=ctx.job.series_id,
            kind=kind,
            media_type=media_type,
            provenance=provenance,
            license_record=license_record,
            extension=path.suffix or ".bin",
            name=path.name,
            asset_id=f"asset_{identity}",
        )

    def script(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the script operation."
        ctx.check_controls()
        resolved = self._context(ctx)
        schema = {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "logline": {"type": "string"},
                "dialogue": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {"speaker": {"type": "string"}, "text": {"type": "string"}},
                        "required": ["speaker", "text"],
                    },
                },
            },
            "required": ["title", "logline", "dialogue"],
        }
        generated = ctx.registry.get("mock-text").generate_text(
            ctx.job.inputs.get("prompt", "A cartoon episode"),
            schema,
            context=resolved,
            seed=7,
        )
        characters = resolved.characters
        speaker = characters[0].name if characters else "Narrator"
        lines = [DialogueLine(speaker=speaker, text=generated["dialogue"][0]["text"])]
        item_id = "scene-0"
        if not ctx.item_complete("script", item_id):
            ctx.save_item(
                "script",
                item_id,
                {
                    "name": "Opening",
                    "description": generated["logline"],
                    "dialogue": [line.model_dump(mode="json") for line in lines],
                },
            )
        item = ctx.load_item("script", item_id) or {}
        script = {
            "title": generated["title"],
            "logline": generated["logline"],
            "scenes": [item],
            "context_characters": [
                {"id": c.id, "name": c.name, "version": c.current_version} for c in characters
            ],
            "context_hash": ctx.job.inputs.get("context_hash", ""),
        }
        ctx.write_json("script/script.json", script)
        return {"script": script}

    def storyboard(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the storyboard operation."
        ctx.check_controls()
        episode = self._episode(ctx)
        script = ctx.state["outputs"]["script"]
        resolved = self._context(ctx)
        scene_id = f"scene_{episode.id}"
        shot_id = f"shot_{episode.id}_0"
        names = [character.name for character in resolved.characters] or ["Narrator"]
        shot = Shot(
            id=shot_id,
            scene_id=scene_id,
            index=0,
            camera="wide establishing shot",
            duration=2.0,
            characters_present=names,
            dialogue=[DialogueLine(speaker=names[0], text="Mock cartoon dialogue")],
            action="The characters begin their adventure",
            background=resolved.bible.style_guide.visual_style,
            mood=resolved.bible.tone,
        )
        scene = Scene(
            id=scene_id,
            episode_id=episode.id,
            index=0,
            name="Opening",
            description=script["logline"],
            shots=[shot],
        )
        storyboard = {"scenes": [scene.model_dump(mode="json")]}
        ctx.write_json("storyboard/storyboard.json", storyboard)
        return {"storyboard": storyboard}

    def voices(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the voices operation."
        ctx.check_controls()
        storyboard = ctx.state["outputs"]["storyboard"]
        resolved = self._context(ctx)
        manifest: list[dict[str, Any]] = []
        total = sum(
            len(shot["characters_present"])
            for scene in storyboard["scenes"]
            for shot in scene["shots"]
        )
        completed = 0
        for scene in storyboard["scenes"]:
            for shot in scene["shots"]:
                for name in shot["characters_present"]:
                    character = next((c for c in resolved.characters if c.name == name), None)
                    voice = (
                        next((v for v in resolved.voices if v.character_id == character.id), None)
                        if character
                        else None
                    )
                    if voice is None:
                        voice = VoiceProfile(
                            id=f"default_voice_{name}",
                            series_id=resolved.series_id,
                            character_id=character.id if character else None,
                            name="Default mock voice",
                        )
                    item = f"{shot['id']}-{name}"
                    output = ctx.episode_dir / "audio" / f"{item.replace(' ', '_')}.wav"
                    ctx.progress(completed, total, item)
                    if not ctx.item_complete("voices", item):
                        source_asset_id = None
                        if voice.default_effect_chain_id:
                            from toonforge.audio_fx.apply import apply_chain

                            preset = self.repository.get_preset(
                                ctx.job.user_id, resolved.series_id, voice.default_effect_chain_id
                            )
                            raw_output = output.with_name(f"{output.stem}.raw{output.suffix}")
                            ctx.registry.get("mock-tts").synthesize(
                                "Mock cartoon dialogue", voice, raw_output
                            )
                            source_asset = self._record_asset(
                                ctx,
                                raw_output,
                                kind="audio",
                                provider="mock-tts",
                                model="mock-tts-v1",
                                prompt="Mock cartoon dialogue",
                                media_type="audio/wav",
                                parameters={"character_id": character.id if character else None},
                            )
                            source_asset_id = source_asset.id
                            apply_chain(raw_output, preset.chain, output)
                            raw_output.unlink(missing_ok=True)
                        else:
                            ctx.registry.get("mock-tts").synthesize(
                                "Mock cartoon dialogue", voice, output
                            )
                        asset = self._record_asset(
                            ctx,
                            output,
                            kind="audio",
                            provider="mock-tts",
                            model="mock-tts-v1",
                            prompt="Mock cartoon dialogue",
                            media_type="audio/wav",
                            parameters={
                                "character_id": character.id if character else None,
                                "effect_preset_id": voice.default_effect_chain_id,
                            },
                        )
                        ctx.save_item(
                            "voices",
                            item,
                            {
                                "path": str(output.relative_to(ctx.episode_dir)),
                                "asset_id": asset.id,
                                "source_asset_id": source_asset_id,
                            },
                        )
                    saved = ctx.load_item("voices", item) or {
                        "path": str(output.relative_to(ctx.episode_dir))
                    }
                    if not saved.get("asset_id"):
                        asset = self._record_asset(
                            ctx,
                            output,
                            kind="audio",
                            provider="mock-tts",
                            model="mock-tts-v1",
                            prompt="Mock cartoon dialogue",
                            media_type="audio/wav",
                        )
                        saved["asset_id"] = asset.id
                        ctx.save_item("voices", item, saved)
                    manifest.append(
                        {
                            "shot_id": shot["id"],
                            "character": name,
                            "voice_id": voice.id,
                            "effect_preset_id": voice.default_effect_chain_id,
                            **saved,
                        }
                    )
                    completed += 1
                    ctx.progress(completed, total, item)
        if total == 0:
            ctx.progress(0, 0, "voices")
        result = {"clips": manifest}
        ctx.write_json("audio/voice_manifest.json", result)
        return {"voice_manifest": result}

    def visuals(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the visuals operation."
        ctx.check_controls()
        storyboard = ctx.state["outputs"]["storyboard"]
        manifest: list[dict[str, Any]] = []
        total = sum(len(scene["shots"]) for scene in storyboard["scenes"])
        completed = 0
        for scene in storyboard["scenes"]:
            for shot in scene["shots"]:
                output = ctx.episode_dir / "assets" / f"{shot['id']}.png"
                ctx.progress(completed, total, shot["id"])
                if not ctx.item_complete("visuals", shot["id"]):
                    prompt = f"{shot['background']} {shot['action']}"
                    ctx.registry.get("mock-image").generate(
                        prompt,
                        output,
                        seed=11,
                        size=(160, 120),
                    )
                    asset = self._record_asset(
                        ctx,
                        output,
                        kind="image",
                        provider="mock-image",
                        model="mock-image-v1",
                        prompt=prompt,
                        seed=11,
                        media_type="image/png",
                        parameters={"shot_id": shot["id"]},
                    )
                    ctx.save_item(
                        "visuals",
                        shot["id"],
                        {
                            "path": str(output.relative_to(ctx.episode_dir)),
                            "asset_id": asset.id,
                        },
                    )
                saved = ctx.load_item("visuals", shot["id"]) or {
                    "path": str(output.relative_to(ctx.episode_dir))
                }
                if not saved.get("asset_id"):
                    asset = self._record_asset(
                        ctx,
                        output,
                        kind="image",
                        provider="mock-image",
                        model="mock-image-v1",
                        prompt=f"{shot['background']} {shot['action']}",
                        seed=11,
                        media_type="image/png",
                    )
                    saved["asset_id"] = asset.id
                    ctx.save_item("visuals", shot["id"], saved)
                manifest.append({"shot_id": shot["id"], **saved})
                completed += 1
                ctx.progress(completed, total, shot["id"])
        if total == 0:
            ctx.progress(0, 0, "visuals")
        result = {"images": manifest}
        ctx.write_json("assets/visual_manifest.json", result)
        return {"visual_manifest": result}

    def animation(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the animation operation."
        ctx.check_controls()
        visuals = ctx.state["outputs"]["visual_manifest"]
        manifest: list[dict[str, Any]] = []
        total = len(visuals["images"])
        for completed, image in enumerate(visuals["images"]):
            output = ctx.episode_dir / "shots" / f"{image['shot_id']}.mp4"
            ctx.progress(completed, total, image["shot_id"])
            if not ctx.item_complete("animation", image["shot_id"]):
                prompt = f"Animate {image['shot_id']}"
                ctx.registry.get("mock-video").generate(
                    prompt,
                    output,
                    seed=12,
                    duration=0.5,
                )
                asset = self._record_asset(
                    ctx,
                    output,
                    kind="video",
                    provider="mock-video",
                    model="mock-video-v1",
                    prompt=prompt,
                    seed=12,
                    media_type="video/mp4",
                    parameters={"shot_id": image["shot_id"], "duration": 0.5},
                )
                ctx.save_item(
                    "animation",
                    image["shot_id"],
                    {
                        "path": str(output.relative_to(ctx.episode_dir)),
                        "asset_id": asset.id,
                    },
                )
            saved = ctx.load_item("animation", image["shot_id"]) or {
                "path": str(output.relative_to(ctx.episode_dir))
            }
            if not saved.get("asset_id"):
                asset = self._record_asset(
                    ctx,
                    output,
                    kind="video",
                    provider="mock-video",
                    model="mock-video-v1",
                    prompt=f"Animate {image['shot_id']}",
                    seed=12,
                    media_type="video/mp4",
                )
                saved["asset_id"] = asset.id
                ctx.save_item("animation", image["shot_id"], saved)
            manifest.append({"shot_id": image["shot_id"], **saved})
            ctx.progress(completed + 1, total, image["shot_id"])
        if total == 0:
            ctx.progress(0, 0, "animation")
        result = {"shots": manifest}
        ctx.write_json("shots/animation_manifest.json", result)
        return {"animation_manifest": result}

    def edit(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the edit operation."
        ctx.check_controls()
        animation = ctx.state["outputs"]["animation_manifest"]
        destination = ctx.episode_dir / "render" / "final.mp4"
        if ctx.item_complete("edit", "final"):
            saved = ctx.load_item("edit", "final") or {}
            result = {
                "final_video": saved.get("path", str(destination.relative_to(ctx.episode_dir))),
                "asset_id": saved.get("asset_id"),
            }
            ctx.write_json("render/edit.json", result)
            return {"edit": result}
        if animation["shots"]:
            source = ctx.episode_dir / animation["shots"][0]["path"]
            atomic_write_bytes(destination, source.read_bytes())
            prompt = f"Final render from {animation['shots'][0]['shot_id']}"
            seed = 13
        else:
            prompt = "Final cartoon"
            seed = 14
            ctx.registry.get("mock-video").generate(prompt, destination, duration=0.5)
        asset = self._record_asset(
            ctx,
            destination,
            kind="video",
            provider="mock-video",
            model="mock-video-v1",
            prompt=prompt,
            seed=seed,
            media_type="video/mp4",
            parameters={"episode_id": ctx.job.episode_id},
        )
        saved = {
            "path": str(destination.relative_to(ctx.episode_dir)),
            "asset_id": asset.id,
        }
        ctx.save_item("edit", "final", saved)
        result = {"final_video": saved["path"], "asset_id": asset.id}
        ctx.write_json("render/edit.json", result)
        return {"edit": result}

    def final(self, ctx: StageContext) -> dict[str, Any]:
        "Perform the final operation."
        ctx.check_controls()
        episode = self._episode(ctx)
        episode.status = "completed"
        episode.completed_at = episode.updated_at
        self.repository.save_episode(episode)
        entry_id = f"continuity_{episode.id}"
        existing = {
            entry.id
            for entry in self.repository.list_continuity(ctx.job.user_id, ctx.job.series_id)
        }
        if entry_id not in existing:
            self.repository.append_continuity(
                ctx.job.user_id,
                ctx.job.series_id,
                ContinuityEntry(
                    id=entry_id,
                    series_id=episode.series_id,
                    episode_id=episode.id,
                    summary=f"Completed mock episode: {episode.name}",
                    events=[episode.prompt],
                    running_gags=["The deterministic mock adventure continues"],
                ),
            )
        edit = ctx.state["outputs"]["edit"]
        final_asset = None
        if edit.get("asset_id"):
            sidecars = list(
                (self.workspace.ensure_user_dir(ctx.job.user_id) / "library" / "assets").glob(
                    f"*/*.{edit['asset_id']}.json"
                )
            )
            if sidecars:
                final_asset = json.loads(sidecars[0].read_text(encoding="utf-8"))
        provenance = {
            "episode_id": episode.id,
            "provider": "mock",
            "model": "mock-episode-v1",
            "model_version": "mock-episode-v1",
            "license": {
                "identifier": "unknown",
                "name": "Mock episode output; commercial rights require verification",
                "commercial_ok": False,
                "verification": "verify",
            },
            "final_asset": final_asset,
            "resolved_context_versions": episode.entity_versions,
            "scope": "deterministic mock output; no real AI generation or model weights",
        }
        ctx.write_json("provenance/final.json", provenance)
        result = {
            "final": {
                "video": edit["final_video"],
                "asset_id": edit.get("asset_id"),
                "provenance": "provenance/final.json",
            }
        }
        ctx.write_json("render/final.json", result)
        return result


def build_mock_episode_pipeline(
    workspace: Workspace, repository: LibraryRepository, registry: ProviderRegistry
) -> Pipeline:
    "Perform the build mock episode pipeline operation."
    return MockEpisodePipeline(workspace, repository, registry).pipeline()
