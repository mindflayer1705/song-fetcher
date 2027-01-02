from __future__ import annotations

import hashlib
import json
import random
import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from .config import Settings
from .lyrics import LyricsResult

CORE_EMOTIONS = (
    "sadness",
    "heartbreak",
    "love",
    "bittersweet",
    "nostalgia",
    "hope",
    "surprise",
    "betrayal",
    "wonder",
    "comfort",
)

EMOTION_ALIASES: dict[str, str] = {
    "sad": "sadness",
    "grief": "sadness",
    "lonely": "sadness",
    "melancholy": "sadness",
    "melancholic": "sadness",
    "crying": "sadness",
    "cry": "sadness",
    "breakup": "heartbreak",
    "broken": "heartbreak",
    "pain": "heartbreak",
    "romantic": "love",
    "romance": "love",
    "crush": "love",
    "affection": "love",
    "emotional": "bittersweet",
    "longing": "bittersweet",
    "miss": "nostalgia",
    "memories": "nostalgia",
    "nostalgic": "nostalgia",
    "childhood": "nostalgia",
    "happy": "hope",
    "inspiring": "hope",
    "healing": "hope",
    "uplifting": "hope",
    "twist": "surprise",
    "shock": "surprise",
    "mystery": "surprise",
    "reveal": "surprise",
    "revenge": "betrayal",
    "thriller": "betrayal",
    "dark": "betrayal",
    "fantasy": "wonder",
    "epic": "wonder",
    "magical": "wonder",
    "magic": "wonder",
    "cozy": "comfort",
    "peaceful": "comfort",
    "calm": "comfort",
    "warm": "comfort",
}

WORLD_SETTINGS = (
    "everyday",
    "slice_of_life",
    "fantasy",
    "magical_realism",
    "cyberpunk",
)

HOOK_STYLES = (
    "cold_open_mystery",
    "emotional_confession",
    "countdown_warning",
    "pov_moment",
    "visual_contrast",
)

TWIST_TYPES = (
    "hidden_sacrifice",
    "time_loop_memory",
    "secret_identity",
    "unsent_message",
    "wrong_assumption",
)

VISUAL_STYLES: dict[str, str] = {
    "spider_vector": (
        "stylized Spider-Verse comic vector graphics illustration, bold clean vector ink outlines, "
        "cel-shaded graphic color blocking, halftone Ben-Day dot shading, subtle chromatic RGB edge split, "
        "dynamic dutch camera angles, kinetic diagonal speed lines, expressive geometric lighting, vertical 9:16"
    ),
    "anime_cinema": (
        "cinematic Makoto Shinkai-inspired anime illustration, vertical 9:16, rain-glossy city streets, "
        "warm tungsten interior light, shallow depth of field, delicate film grain"
    ),
    "slice_of_life_anime": (
        "soft Kyoto Animation-style slice-of-life anime art, vertical 9:16, golden-hour window dust motes, "
        "hand-painted clouds, cozy nostalgic palette"
    ),
    "comic_noir": (
        "high-contrast graphic novel vector noir illustration, heavy black ink silhouettes, halftone shadow gradients, "
        "selective neon crimson and electric cyan accents, vertical 9:16"
    ),
}


def normalize_visual_style(raw: str | None) -> str:
    val = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in VISUAL_STYLES:
        return val
    if any(k in val for k in ("spider", "vector", "comic", "halftone", "brand_new")):
        return "spider_vector"
    if "noir" in val:
        return "comic_noir"
    if "slice" in val:
        return "slice_of_life_anime"
    if "anime" in val:
        return "anime_cinema"
    return "spider_vector"


def normalize_emotion(raw: str | None) -> str:
    val = (raw or "").strip().lower()
    if val in CORE_EMOTIONS:
        return val
    if val in EMOTION_ALIASES:
        return EMOTION_ALIASES[val]
    for alias, target in EMOTION_ALIASES.items():
        if alias in val:
            return target
    return "bittersweet"


def normalize_world(raw: str | None) -> str:
    val = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in WORLD_SETTINGS:
        return val
    if "fantas" in val or "magic" in val:
        return "fantasy"
    if "cyber" in val or "sci" in val or "future" in val:
        return "cyberpunk"
    if "slice" in val or "school" in val or "cafe" in val:
        return "slice_of_life"
    if "real" in val:
        return "magical_realism"
    return "everyday"


def compute_outro_window(video_duration_sec: float, requested_outro_sec: float | None = None) -> tuple[float, float, float]:
    """Return `(outro_start_sec, outro_end_sec, outro_duration_sec)`.

    Enforces the 15-20 second song outro rule whenever the video is >= 35 seconds long.
    """
    total = max(10.0, round(float(video_duration_sec), 2))
    if total >= 45.0:
        default_outro = 18.0
        outro = requested_outro_sec if requested_outro_sec is not None else default_outro
        outro = max(15.0, min(20.0, float(outro)))
    elif total >= 35.0:
        outro = requested_outro_sec if requested_outro_sec is not None else 15.0
        outro = max(15.0, min(min(20.0, total - 15.0), float(outro)))
    else:
        # Very short reels (<35s): keep ~40% for the song climax so buildup still fits
        outro = round(max(6.0, min(15.0, total * 0.4)), 2)
    outro = round(outro, 2)
    outro_start = round(total - outro, 2)
    return outro_start, total, outro


def plan_song_queries(emotion: str, world_setting: str, theme: str = "") -> list[str]:
    """Generate targeted free-music search queries matched to an emotion & world."""
    emo = normalize_emotion(emotion)
    world = normalize_world(world_setting)

    base_map: dict[str, list[str]] = {
        "sadness": ["sad emotional piano", "melancholic violin", "rainy lonely acoustic"],
        "heartbreak": ["sad piano ballad", "emotional cello", "melancholic guitar"],
        "love": ["romantic soft piano", "warm acoustic love", "gentle orchestral romance"],
        "bittersweet": ["bittersweet piano", "emotional ambient piano", "calm nostalgic guitar"],
        "nostalgia": ["nostalgic piano", "lofi nostalgic guitar", "retro mellow memories"],
        "hope": ["inspiring cinematic piano", "uplifting emotional strings", "hopeful sunrise acoustic"],
        "surprise": ["mysterious cinematic piano", "dramatic tension strings", "curious ambient build"],
        "betrayal": ["dark cinematic strings", "dramatic suspense piano", "tense emotional orchestral"],
        "wonder": ["ethereal fantasy orchestral", "magical celestial harp", "epic ambient wonder"],
        "comfort": ["cozy calm piano", "soothing lofi rain", "gentle warm acoustic"],
    }
    queries = list(base_map.get(emo, base_map["bittersweet"]))
    if world == "fantasy":
        queries.insert(0, f"{emo} fantasy orchestral harp")
    elif world == "cyberpunk":
        queries.insert(0, f"{emo} ambient synthwave")
    if theme.strip():
        clean_theme = " ".join(re.findall(r"[a-zA-Z0-9]+", theme)[:3]).lower()
        if clean_theme:
            queries.insert(0, f"{clean_theme} {emo} music")
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out[:4]


@dataclass(slots=True)
class CharacterProfile:
    name: str
    role: str
    visual_description: str
    emotional_trait: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class StoryScene:
    scene_index: int
    phase: str  # "hook" | "setup" | "build" | "twist" | "outro_song"
    start_sec: float
    end_sec: float
    duration_sec: float
    is_song_outro: bool
    emotion_intensity: int  # 1..10
    narration: str
    on_screen_text: str
    anime_visual_prompt: str
    camera_motion: str
    audio_cue: str
    song_volume_pct: int
    voiceover_volume_pct: int = 100
    voiceover_delivery: str = "intimate measured narration"
    lyric_cue: str | None = None
    storyboard_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SongSyncPlan:
    song_title: str
    song_artist: str
    song_duration_sec: float | None
    video_duration_sec: float
    song_start_offset_sec: float
    outro_start_sec: float
    outro_end_sec: float
    outro_duration_sec: float
    intro_volume_pct: int
    build_volume_pct: int
    twist_drop_sec: float
    outro_volume_pct: int
    sync_strategy: str
    ending_lyrics: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class InstagramPackaging:
    caption: str
    pinned_comment: str
    hashtags: list[str]
    cover_frame_prompt: str
    loop_note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class StoryPlan:
    story_id: str
    fingerprint: str
    title: str
    logline: str
    emotion: str
    world_setting: str
    hook_style: str
    twist_type: str
    duration_sec: float
    hook_line: str
    visual_hook: str
    plot_twist: str
    generator: str  # "builtin" | "gemini" | "openai_compatible"
    visual_style: str
    voiceover_script: str
    characters: list[CharacterProfile]
    scenes: list[StoryScene]
    song_sync_plan: SongSyncPlan
    instagram_packaging: InstagramPackaging
    viewer_engagement_analysis: dict[str, Any]
    emotional_arc: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "story_id": self.story_id,
            "fingerprint": self.fingerprint,
            "title": self.title,
            "logline": self.logline,
            "emotion": self.emotion,
            "world_setting": self.world_setting,
            "hook_style": self.hook_style,
            "twist_type": self.twist_type,
            "duration_sec": self.duration_sec,
            "hook_line": self.hook_line,
            "visual_hook": self.visual_hook,
            "plot_twist": self.plot_twist,
            "generator": self.generator,
            "visual_style": self.visual_style,
            "voiceover_script": self.voiceover_script,
            "characters": [c.to_dict() for c in self.characters],
            "scenes": [s.to_dict() for s in self.scenes],
            "song_sync_plan": self.song_sync_plan.to_dict(),
            "instagram_packaging": self.instagram_packaging.to_dict(),
            "viewer_engagement_analysis": self.viewer_engagement_analysis,
            "emotional_arc": self.emotional_arc,
        }


# Curated everyday + fantasy anime blueprints per emotion (real-life details, hooks, twists)
_CHARACTER_POOLS: list[tuple[tuple[str, str, str], tuple[str, str, str]]] = [
    (
        ("Ren", "young courier with dark windswept hair, worn canvas satchel, tired kind eyes", "hides grief behind quiet routines"),
        ("Mina", "warm-eyed student wearing a mustard knit scarf, holding a battered notebook", "notices small kindnesses nobody else sees"),
    ),
    (
        ("Aoi", "late-night convenience store clerk with silver-rimmed glasses and oversized navy hoodie", "collects unfinished wishes from strangers"),
        ("Kaito", "rain-soaked violinist with ink-stained fingers and a cracked instrument case", "plays to remember someone he cannot name"),
    ),
    (
        ("Hana", "bakery apprentice with flour on her cheek, braided auburn hair, and faded red apron", "saves the last warm loaf every midnight"),
        ("Sora", "quiet commuter in a slate coat holding a scratched silver wristwatch", "keeps returning to the same station platform"),
    ),
    (
        ("Yui", "rooftop photographer with a vintage film camera strap and short charcoal bob", "frames moments people wish they could freeze"),
        ("Haru", "gentle bookshop owner with rolled-up linen sleeves and a folded paper crane bookmark", "remembers every story but forgets his own"),
    ),
    (
        ("Nami", "night-train artist wearing headphones around her neck and carrying a charcoal sketchbook", "draws doors that only appear after midnight"),
        ("Toma", "watchmaker's apprentice with amber eyes and brass magnifying loupe on his forehead", "tries to buy back one single minute"),
    ),
]

_WORLD_VISUAL_STYLE: dict[str, dict[str, str]] = {
    "everyday": {
        "style": "cinematic Makoto Shinkai-inspired anime illustration, vertical 9:16, rain-glossy city streets, warm tungsten interior light, shallow depth of field, delicate film grain",
        "setting_detail": "a quiet late-night train platform glowing amber beneath falling rain",
        "motif": "a cracked phone screen glowing with one unsent message",
    },
    "slice_of_life": {
        "style": "soft Kyoto Animation-style slice-of-life anime art, vertical 9:16, golden-hour window dust motes, hand-painted clouds, cozy nostalgic palette",
        "setting_detail": "a tiny corner bakery just as the streetlamps flicker on at dusk",
        "motif": "a chipped ceramic mug warming beside a folded handwritten note",
    },
    "fantasy": {
        "style": "breathtaking Ghibli meets modern ufotable fantasy anime art, vertical 9:16, floating paper lanterns, bioluminescent rain petals, sweeping volumetric light",
        "setting_detail": "a skybridge clocktower overlooking drifting cloud-sea islands at twilight",
        "motif": "a glowing glass hourglass holding one last golden spark",
    },
    "magical_realism": {
        "style": "dreamlike modern anime cinema, vertical 9:16, ordinary neighborhood merged with floating starlight threads, reflective puddles mirroring distant galaxies",
        "setting_detail": "an empty rooftop laundry line where paper cranes drift upward like embers",
        "motif": "a fading cassette tape that replays forgotten footsteps",
    },
    "cyberpunk": {
        "style": "moody neon anime film frame, vertical 9:16, cyan and magenta reflections on rain-slick asphalt, glowing holographic transit signs, intimate human close-ups",
        "setting_detail": "an elevated mono-rail window above a humming midnight megacity",
        "motif": "a scratched memory chip blinking softly in an open palm",
    },
}

_STORY_BLUEPRINTS: dict[str, list[dict[str, str]]] = {
    "sadness": [
        {
            "title": "The Seat I Still Keep Warm",
            "hook": "For 300 nights, {a} bought two train tickets—even though {b} stopped coming home.",
            "visual_hook": "extreme close-up of two wet paper train tickets placed on an empty bench while rain streaks the window",
            "setup": "Every evening at 9:14, {a} sits beside {setting_detail}, leaving the window seat open and placing {motif} right where {b} used to lean.",
            "build": "Strangers stop asking why the second cup of tea always goes cold. The wind slides across the empty floor, and {a} whispers the same half-finished joke into the glass.",
            "twist": "When the conductor finally picks up the untouched ticket, he turns it over—every date was signed back by {b} from the hospital window across the tracks before she passed.",
            "outro_1": "Silence finally breaks as {a} clutches the stack of signed tickets against his chest while the rain softens into dawn light.",
            "outro_2": "A phantom reflection of {b} smiles once in the train glass, mouthing 'you made it,' before dissolving into golden morning rays.",
            "loop": "Cut the final frame back to the exact two tickets on the bench so the replay feels like an eternal memory.",
        },
        {
            "title": "Voice Note Number 47",
            "hook": "Never delete the boring voice notes. You won't know which one is the last.",
            "visual_hook": "trembling thumb hovering over a glowing phone screen reading '47 saved messages — 0:18 left' in a dim blue bedroom",
            "setup": "On quiet nights near {setting_detail}, {a} replays the ordinary errands {b} once left—grocery lists, sleepy laughs, rain tapping on an umbrella.",
            "build": "The phone battery drops toward two percent. {a} realizes she has memorized every breath between words, terrified of forgetting the sound of {b}'s voice.",
            "twist": "Hidden at the very end of the final note, after ten seconds of static, {b} quietly says: 'If you're still awake listening to this, step outside—look at the sky.'",
            "outro_1": "{a} runs barefoot to the balcony with tears catching the cold night air as the song swells full volume.",
            "outro_2": "A single streak of starlight crosses the clouds above {setting_detail}, and for the first time in a year, {a} exhales and smiles through the tears.",
            "loop": "End with the voice-note waveform softly pulsing into the opening screen's blue glow.",
        },
    ],
    "heartbreak": [
        {
            "title": "We Became Polite Strangers",
            "hook": "The saddest breakup doesn't end with screaming. It ends with 'take care.'",
            "visual_hook": "two shadows walking opposite directions across a rain-soaked crosswalk, umbrellas brushing once without stopping",
            "setup": "{a} and {b} used to share headphones beside {setting_detail}, promising they'd never run out of things to say.",
            "build": "Now their texts are one-word answers. {a} holds {motif}, watching the typing indicator appear, pause, vanish, and turn to gray.",
            "twist": "On the day they return each other's keys, {a} opens the worn jacket pocket—and finds the movie stubs from every night {b} claimed to have forgotten.",
            "outro_1": "{a} stands frozen beneath the station clock as the crowd blurs past, realizing they both wanted the other to fight one last time.",
            "outro_2": "The train doors close on {b}'s misty gaze while the song pours out every word neither of them dared to speak.",
            "loop": "Fade out on the crosswalk light blinking from green back to red.",
        },
    ],
    "love": [
        {
            "title": "Every Umbrella Was Borrowed",
            "hook": "{a} thought {b} was the clumsiest person alive—until the rain finally stopped.",
            "visual_hook": "two characters sharing a tilted clear umbrella as neon raindrops bloom like sparks between their shoulders",
            "setup": "All monsoon season near {setting_detail}, {b} kept 'forgetting' her umbrella just so {a} would have to walk her past the corner bridge.",
            "build": "Their shoulders bumped closer every Friday. {a} carried {motif} in his pocket, rehearsing a single sentence and losing his nerve at every streetlight.",
            "twist": "When summer finally arrives and the sky turns spotless blue, {b} walks out holding her own umbrella—open in the sunshine—and quietly hands him half the shade.",
            "outro_1": "Time slows as golden sunlight floods through the translucent umbrella while {a} finally laughs and matches her stride.",
            "outro_2": "Their fingers brush and stay linked down the quiet street as the full song swells into a warm anime horizon.",
            "loop": "Close on the bright umbrella silhouette matching the rain umbrella opening shot.",
        },
    ],
    "bittersweet": [
        {
            "title": "The Last Light on the Rooftop",
            "hook": "Some people don't enter your life to stay. They come to teach you how to breathe again.",
            "visual_hook": "wind tossing white curtains across a golden-hour rooftop as two silhouettes share one pair of wired earphones",
            "setup": "Every evening before graduation, {a} and {b} met above {setting_detail} with {motif} and a promise to pause time.",
            "build": "The days grew shorter. Neither mentioned the moving boxes stacked quietly behind their bedroom doors or the tickets waiting for Monday morning.",
            "twist": "Before leaving, {b} slips the left earbud into {a}'s bag with a tiny note: 'Keep this half—so the next time you hear this song, we're still listening together.'",
            "outro_1": "Years later, in a city painted with unfamiliar lights, {a} hits play on the same track and feels the rooftop breeze rush back.",
            "outro_2": "Far away under the exact same twilight sky, {b} pauses beside a train window and smiles as the song fades softly into stars.",
            "loop": "Match the final twilight cloud shape to the opening golden-hour sky.",
        },
    ],
    "nostalgia": [
        {
            "title": "Summer of 2016 Never Ended",
            "hook": "Wait—when was the exact last day you played outside without checking the time?",
            "visual_hook": "sun-bleached polaroid snapping into vivid animated motion showing cicadas, popsicles, and spinning bicycle wheels",
            "setup": "{a} cleans out an old desk drawer near {setting_detail} and uncovers {motif} still smelling faintly of rain and pencil shavings.",
            "build": "Memories spill over: racing streetlights home, scraped knees, laughing until your stomach hurt, believing the people around you would always live down the block.",
            "twist": "At the back of the box sits a scribbled map to a treehouse promise—and when {a} walks there tonight, {b} is already sitting on the steps waiting.",
            "outro_1": "They sit shoulder to shoulder without rushing a single word, letting the childhood skyline glow like amber film.",
            "outro_2": "Fireflies lift between them as the song blooms into pure nostalgia, turning one ordinary night into a forever frame.",
            "loop": "Dissolve the glowing fireflies back into the dust motes of the polaroid box.",
        },
    ],
    "hope": [
        {
            "title": "Tomorrow Has Your Name On It",
            "hook": "If you feel like quitting tonight, watch what happens to the person who waited one more morning.",
            "visual_hook": "dark room filled with crumpled pages suddenly pierced by a sharp amber beam of sunrise hitting a tired face",
            "setup": "{a} had spent months feeling invisible beside {setting_detail}, staring at {motif} and believing every door had already locked.",
            "build": "Every small step felt pointless. Rejection after rejection stacked up until silence became louder than anger.",
            "twist": "Then a stranger—{b}—slides a steaming cup across the counter and shows {a} a cracked notebook where {a}'s tiny discarded sketch once saved {b}'s hardest night.",
            "outro_1": "Tears turn breathless as {a} realizes even unseen kindness ripples farther than pain ever can.",
            "outro_2": "Clouds shatter into blazing sunrise over {setting_detail} as the song rises triumphantly and {a} walks into the light.",
            "loop": "End on the wide sunrise beam that mirrors the opening sliver of light.",
        },
    ],
    "surprise": [
        {
            "title": "The Stranger Who Knew My Childhood Song",
            "hook": "Don't ignore it when a total stranger hums the melody only your mother knew.",
            "visual_hook": "freeze-frame shock as {a}'s coffee cup stops mid-air, reflection widening inside the dark glass",
            "setup": "On an ordinary midnight near {setting_detail}, {b} quietly hums five notes while holding {motif}—notes never recorded anywhere on earth.",
            "build": "{a}'s pulse spikes. Every time she tries to ask who taught him, the train roar drowns her voice and the hallway lights blink once.",
            "twist": "When {b} finally turns around and pulls off his scarf, the tiny scar above his brow reveals the truth—he is the older brother lost in the flood ten years ago, carrying her childhood keychain.",
            "outro_1": "Everything shatters into stunned disbelief before {a} drops her bag and runs straight into the brother she thought was gone forever.",
            "outro_2": "Rain turns luminous under the platform lamps as the song swells full heart over their long-overdue embrace.",
            "loop": "Hold on the gleaming keychain swinging softly into the opening reflection.",
        },
    ],
    "betrayal": [
        {
            "title": "The Promise Was Always a Trap",
            "hook": "The person smiling brightest in your corner is sometimes the one sharpening the knife.",
            "visual_hook": "dramatic split-screen anime shot: a warm handshake in foreground while a shadow behind the glass pockets a stolen key",
            "setup": "{a} trusted {b} with everything beside {setting_detail}, sharing every plan, secret fear, and {motif} without hesitation.",
            "build": "Small cracks appear: missing pages, whispered calls that stop the moment {a} enters, a door left unlocked one cold night.",
            "twist": "The final letter exposed the betrayal—{b} sold the dream for a spotlight—yet {a} had already swapped the real blueprint weeks earlier, watching the truth reveal itself.",
            "outro_1": "No shouting, no begging. {a} sets {motif} calmly on the table and walks out while the city lights bleed behind {b}'s stunned face.",
            "outro_2": "Rain washes the street clean as the song slams into its haunting finale—freedom hurts, but betrayal never gets the last word.",
            "loop": "Final silhouette turning away mirrors the cold shadow from frame one.",
        },
    ],
    "wonder": [
        {
            "title": "The Train That Leaves After 12:59",
            "hook": "If you ever see Platform Zero appear for sixty seconds, step on board.",
            "visual_hook": "ordinary subway wall dissolving into a shimmering star-ocean railway while floating lanterns drift past",
            "setup": "Exhausted after a lonely shift near {setting_detail}, {a} spots {b} holding {motif} beside a glowing bronze ticket gate nobody else can see.",
            "build": "One step inside and gravity softens. The city melts into floating clouds, whale-shaped constellations, and paper towns ringing with distant bells.",
            "twist": "The conductor reveals the secret of Platform Zero: every passenger carries one regret—and the ticket lets them give that memory to their younger self as courage.",
            "outro_1": "{a} releases {motif} into the swirling sky where it bursts into a thousand glowing lanterns drifting back toward earth.",
            "outro_2": "The camera pulls skyward through glittering galaxies as the song carries {a} home—changed forever by one impossible minute.",
            "loop": "Descending lantern light resolves smoothly back into the blinking subway lamp.",
        },
    ],
    "comfort": [
        {
            "title": "Open Until You Feel Better",
            "hook": "You don't have to be strong tonight. Just sit by the warm lamp for one minute.",
            "visual_hook": "steaming tea poured into a ceramic cup while gentle rain taps softly on a glowing amber café window",
            "setup": "After carrying a heavy week alone, {a} slips inside {setting_detail}, hiding trembling hands beside {motif}.",
            "build": "{b} doesn't pry, doesn't rush, doesn't offer cheap advice—just slides over a warm blanket and lets the quiet room hold the weight.",
            "twist": "Inside the paper napkin lies a tiny hand-drawn star from {b}: 'Nobody notices the days you barely survived. I did. Stay as long as you need.'",
            "outro_1": "The tight knot inside {a}'s chest finally unclenches as soft rain hums against the glass.",
            "outro_2": "Outside, storm clouds thin into silver moonlight while the full song wraps the ending like a quiet hug.",
            "loop": "Slowly push into the glowing window lamp so the loop feels endlessly calm.",
        },
    ],
}

_HOOK_PREFIX: dict[str, str] = {
    "cold_open_mystery": "",
    "emotional_confession": "Nobody talks about this: ",
    "countdown_warning": "Watch till the last 18 seconds. ",
    "pov_moment": "POV: ",
    "visual_contrast": "Look closely at the very end. ",
}

_CAMERA_MOTIONS = (
    "whip-in dolly zoom + RGB smear frame toward eyes (12fps Spider-Verse cadence)",
    "smooth multi-layer parallax pan with swaying scarf & angled rain streaks",
    "slow creeping push-in, dutch tilt 6°, drifting bokeh & halftone pulse",
    "sweeping upward pullback revealing glowing neon skyline & light bloom",
    "sharp snap-zoom freeze + diagonal comic panel split + micro camera shake",
    "cinematic slow-motion orbit with radiant particles, wave rings & loop fade",
)


def _pick_best_song_offset(
    song_duration_sec: float | None,
    video_duration_sec: float,
    lyrics: LyricsResult,
) -> tuple[float, str]:
    """Pick the best start offset so synced lyrics peak right inside the final 15-20s outro."""
    if not song_duration_sec or song_duration_sec <= video_duration_sec + 3.0:
        return 0.0, "start_to_end_full_track"

    max_offset = max(0.0, round(song_duration_sec - video_duration_sec, 2))
    if lyrics.synced_lines and len(lyrics.synced_lines) >= 3:
        # Slide window over real lyric timestamps to maximize density, weighted toward the ending chorus
        best_off = max(0.0, round(lyrics.synced_lines[0].time_sec - 2.0, 2))
        best_off = min(best_off, max_offset)
        best_score = -1.0
        for ln in lyrics.synced_lines:
            cand = min(max_offset, max(0.0, ln.time_sec - 2.0))
            in_win = [x for x in lyrics.synced_lines if cand <= x.time_sec <= cand + video_duration_sec]
            outro_start = cand + video_duration_sec - 18.0
            in_outro = [x for x in in_win if x.time_sec >= outro_start]
            score = len(in_win) * 1.5 + len(in_outro) * 3.0
            if score > best_score:
                best_score = score
                best_off = cand
        return round(best_off, 2), "lyric_climax_window_align"

    return max_offset, "tail_align_to_song_climax"


def _voiceover_delivery_for(phase: str) -> str:
    return {
        "hook": "urgent hushed hook, sharp crisp pause after final word",
        "setup": "warm intimate voiceover, natural breathing cadence",
        "build": "slowly rising tension, slightly lower trembling tone",
        "twist": "brief 0.4s dead-air breath before the reveal, stunned clarity",
        "outro_song": "silent — voiceover fades to 0% so song hits FULL VOLUME",
    }.get(phase, "natural emotional voiceover")


def _format_voiceover_script(scenes: list[StoryScene]) -> str:
    parts: list[str] = []
    for sc in scenes:
        if sc.is_song_outro:
            parts.append(
                f"[{sc.start_sec:.1f}s - {sc.end_sec:.1f}s | {sc.phase.upper()}] "
                f"(NO VOICEOVER — SONG AT 100% FULL VOLUME)"
            )
        else:
            parts.append(
                f"[{sc.start_sec:.1f}s - {sc.end_sec:.1f}s | {sc.phase.upper()} | "
                f"VO {sc.voiceover_volume_pct}% / Song {sc.song_volume_pct}% | {sc.voiceover_delivery}]\n"
                f"{sc.narration}"
            )
    return "\n\n".join(parts)


def _format_song_cue(volume: int, phase: str) -> str:
    if phase == "outro_song":
        return f"Song FULL VOLUME ({volume}%) — VO 0%, emotional vector montage payoff"
    if phase == "twist":
        return f"Brief breath drop then swell ({volume}%) right on the reveal"
    if phase == "hook":
        return f"Song enters softly under voiceover hook ({volume}%)"
    return f"Song ducked cleanly ({volume}%) beneath voiceover"


def _build_builtin_story(
    *,
    song_title: str,
    song_artist: str,
    song_duration_sec: float | None,
    lyrics: LyricsResult,
    video_duration_sec: float,
    outro_sec: float | None,
    emotion: str,
    world_setting: str,
    hook_style: str,
    twist_type: str,
    visual_style: str = "spider_vector",
    song_genre: str = "",
    is_famous_song: bool = False,
    custom_theme: str = "",
    avoid_fingerprints: set[str] | None = None,
    rng: random.Random | None = None,
) -> StoryPlan:
    chooser = rng or random
    emo = normalize_emotion(emotion)
    world = normalize_world(world_setting)
    vstyle = normalize_visual_style(visual_style)
    style_prompt = VISUAL_STYLES[vstyle]
    avoid = avoid_fingerprints or set()

    blueprints = _STORY_BLUEPRINTS.get(emo, _STORY_BLUEPRINTS["bittersweet"])
    world_cfg = _WORLD_VISUAL_STYLE[world]

    # Try to pick a non-repeating blueprint + character pairing
    chosen_bp = blueprints[0]
    chosen_pair = _CHARACTER_POOLS[0]
    fingerprint = ""
    for attempt in range(12):
        bp = chooser.choice(blueprints)
        pair = chooser.choice(_CHARACTER_POOLS)
        fp = hashlib.sha256(
            f"{song_title}|{emo}|{world}|{vstyle}|{bp['title']}|{pair[0][0]}|{pair[1][0]}".encode()
        ).hexdigest()[:16]
        if fp not in avoid or attempt == 11:
            chosen_bp = bp
            chosen_pair = pair
            fingerprint = fp
            break

    (name_a, vis_a, trait_a), (name_b, vis_b, trait_b) = chosen_pair
    characters = [
        CharacterProfile(name=name_a, role="Protagonist", visual_description=vis_a, emotional_trait=trait_a),
        CharacterProfile(name=name_b, role="Emotional Anchor", visual_description=vis_b, emotional_trait=trait_b),
    ]

    def fill(text: str) -> str:
        return text.format(
            a=name_a,
            b=name_b,
            setting_detail=world_cfg["setting_detail"],
            motif=world_cfg["motif"],
        )

    outro_start, total_dur, outro_dur = compute_outro_window(video_duration_sec, outro_sec)
    hook_end = round(min(3.0, max(2.0, outro_start * 0.12)), 2)
    build_total = round(outro_start - hook_end, 2)

    setup_end = round(hook_end + build_total * 0.34, 2)
    build_end = round(hook_end + build_total * 0.72, 2)
    twist_start = build_end
    twist_end = outro_start
    outro_mid = round(outro_start + outro_dur * 0.52, 2)

    song_offset, sync_strategy = _pick_best_song_offset(song_duration_sec, total_dur, lyrics)

    # Extract synced lyric cues aligned to each scene's song timestamp window
    def lyric_for(s_sec: float, e_sec: float) -> str | None:
        hits = lyrics.lines_in_window(song_offset + s_sec, song_offset + e_sec)
        if not hits:
            return None
        return " / ".join(ln.text for ln in hits[:2])

    ending_lyrics = [
        ln.text for ln in lyrics.lines_in_window(song_offset + outro_start, song_offset + total_dur)
    ]
    if not ending_lyrics and lyrics.key_lines:
        ending_lyrics = lyrics.key_lines[-2:]

    prefix = _HOOK_PREFIX.get(hook_style, "")
    story_title = chosen_bp["title"]
    hook_line = f"{prefix}{fill(chosen_bp['hook'])}".strip()
    visual_hook = fill(chosen_bp["visual_hook"])
    setup_text = fill(chosen_bp["setup"])
    build_text = fill(chosen_bp["build"])
    twist_text = fill(chosen_bp["twist"])
    outro_1_text = fill(chosen_bp["outro_1"])
    outro_2_text = fill(chosen_bp["outro_2"])
    loop_note = fill(chosen_bp["loop"])

    # Song-Aware "Puzzle AI" mode: weave real song title, artist & lyric imagery directly into the story!
    real_lines = [ln for ln in (lyrics.key_lines or []) if len(ln) >= 12]
    if (is_famous_song or real_lines) and song_title:
        def _pick_twist_line(lines: list[str]) -> str:
            cues = ("changed", "come right back", "come back", "looked", "wait", "miss", "never", "secret", "still", "always", "goodbye", "remember")
            for ln in lines:
                if any(c in ln.lower() for c in cues):
                    return ln
            return lines[2] if len(lines) >= 3 else (lines[-1] if lines else "")

        opening_img = real_lines[0] if len(real_lines) >= 1 else ""
        mid_img = real_lines[1] if len(real_lines) >= 2 else (real_lines[0] if real_lines else "")
        turn_img = _pick_twist_line(real_lines[1:] or real_lines) or (ending_lyrics[0] if ending_lyrics else "")
        genre_vibe = f"{song_genre.lower()} " if song_genre else ""
        story_title = f"When '{song_title}' Plays Again"
        if opening_img:
            hook_line = f'{prefix}The moment "{song_title}" starts playing, {name_a} remembers one line she never meant to lose: "{opening_img}."'.strip()
        else:
            hook_line = f'{prefix}Every time "{song_title}" by {song_artist} echoes after midnight, {name_a} stops cold.'.strip()
        visual_hook = (
            f"bold Spider-Verse split-panel graphic frame: {name_a} freezing mid-step as glowing halftone soundwaves "
            f"from '{song_title}' fracture across {world_cfg['setting_detail']}"
        )
        setup_text = (
            f"In a {genre_vibe}{world.replace('_', ' ')} evening beside {world_cfg['setting_detail']}, "
            f"{name_a} and {name_b} lived inside a quiet moment that felt ordinary—{opening_img or 'sharing one table without checking the clock'}."
        )
        build_text = (
            f"Then subtle distance crept in. {mid_img + ' — ' if mid_img else ''}"
            f"{name_a} keeps returning to {world_cfg['motif']}, replaying how {name_b}'s eyes changed right before the night ended."
        )
        twist_text = (
            f"Just before the final drop, {name_a} realizes what '{song_title}' was really trying to say: "
            f"{name_b} never forgot that night—she had been waiting on the other side of the same memory"
            f"{' (\"' + turn_img + '\")' if turn_img else ''}, hoping {name_a} would listen until the very end."
        )
        outro_1_text = (
            f"Voiceover cuts to pure silence as '{song_title}' by {song_artist} erupts at 100% FULL VOLUME—{name_a} smiles through trembling eyes while bold vector light flares shatter the frame."
        )
        outro_2_text = (
            f"A graphic silhouette of {name_b} turns back under drifting neon/halftone particles, locking eyes with {name_a} for one unforgettable final beat."
        )

    if custom_theme.strip():
        setup_text = f"{setup_text} ({custom_theme.strip()})"

    lyric_echo = f' Lyric motif: "{ending_lyrics[0]}".' if ending_lyrics else ""

    raw_scenes = [
        ("hook", 0.0, hook_end, False, 8, hook_line, hook_line[:86],
         f"{style_prompt}. {visual_hook}. Featuring {name_a} ({vis_a}).",
         _CAMERA_MOTIONS[0], 22, 100),
        ("setup", hook_end, setup_end, False, 4, setup_text, f"{name_a} & {name_b} · {song_title}"[:70],
         f"{style_prompt}. Establishing wide frame of {world_cfg['setting_detail']}. {setup_text} Characters: {name_a} ({vis_a}), {name_b} ({vis_b}).",
         _CAMERA_MOTIONS[1], 26, 100),
        ("build", setup_end, build_end, False, 7, build_text, build_text.split(".")[0][:82],
         f"{style_prompt}. Rising tension geometric close-up with sharp halftone shadow blocks. {build_text} Focus on {world_cfg['motif']}.",
         _CAMERA_MOTIONS[2], 34, 100),
        ("twist", twist_start, twist_end, False, 9, twist_text, "WAIT FOR IT...",
         f"{style_prompt}. Dramatic diagonal comic split-panel reveal, chromatic RGB flash, wide stunned eyes. {twist_text}",
         _CAMERA_MOTIONS[4], 55, 100),
        ("outro_song", outro_start, outro_mid, True, 10, "",
         ending_lyrics[0] if ending_lyrics else f"♪ {song_title}",
         f"{style_prompt}. Peak emotional vector montage, ZERO voiceover, song hits 100% FULL VOLUME. {outro_1_text}{lyric_echo}",
         _CAMERA_MOTIONS[3], 100, 0),
        ("outro_song", outro_mid, total_dur, True, 10, "",
         ending_lyrics[-1] if len(ending_lyrics) >= 2 else (ending_lyrics[0] if ending_lyrics else f"{song_title} — {song_artist}"),
         f"{style_prompt}. Lingering poster-worthy final vector frame built for Instagram replay loop. {outro_2_text} {loop_note}",
         _CAMERA_MOTIONS[5], 100, 0),
    ]

    story_id = f"story_{uuid.uuid4().hex[:12]}"
    scenes: list[StoryScene] = []
    for idx, (phase, s, e, is_outro, intensity, narr, ost, prompt, cam, song_vol, vo_vol) in enumerate(raw_scenes, start=1):
        scenes.append(
            StoryScene(
                scene_index=idx,
                phase=phase,
                start_sec=round(s, 2),
                end_sec=round(e, 2),
                duration_sec=round(e - s, 2),
                is_song_outro=is_outro,
                emotion_intensity=intensity,
                narration=narr,
                on_screen_text=ost,
                anime_visual_prompt=prompt,
                camera_motion=cam,
                audio_cue=_format_song_cue(song_vol, phase),
                song_volume_pct=song_vol,
                voiceover_volume_pct=vo_vol,
                voiceover_delivery=_voiceover_delivery_for(phase),
                lyric_cue=lyric_for(s, e),
                storyboard_url=f"/storyboard/{story_id}/{idx}.svg",
            )
        )

    voiceover_script = _format_voiceover_script(scenes)

    sync_plan = SongSyncPlan(
        song_title=song_title,
        song_artist=song_artist,
        song_duration_sec=song_duration_sec,
        video_duration_sec=total_dur,
        song_start_offset_sec=song_offset,
        outro_start_sec=outro_start,
        outro_end_sec=total_dur,
        outro_duration_sec=outro_dur,
        intro_volume_pct=22,
        build_volume_pct=34,
        twist_drop_sec=twist_start,
        outro_volume_pct=100,
        sync_strategy=sync_strategy,
        ending_lyrics=ending_lyrics,
    )

    hashtags = [
        "#vectoranimation",
        "#spiderversestyle",
        f"#{emo}",
        "#emotionalstory",
        "#storytelling",
        "#reels",
        "#plottwist",
        "#musicstory",
        f"#{re.sub(r'[^a-z0-9]', '', song_artist.lower())}" if song_artist and song_artist != "Unknown Artist" else "#shortfilm",
        "#viralreels",
    ]
    packaging = InstagramPackaging(
        caption=(
            f"{hook_line}\n\n"
            f"Wait for the last {int(round(outro_dur))} seconds when \"{song_title}\" drops at full volume.\n"
            f"Song: \"{song_title}\" — {song_artist}"
        ),
        pinned_comment=f"Did the twist hit you right before \"{song_title}\" kicked in full volume? Drop the next song I should turn into a story.",
        hashtags=hashtags,
        cover_frame_prompt=f"{style_prompt}. Poster thumbnail capturing: {visual_hook}. Bold negative space at top for title '{story_title}'.",
        loop_note=loop_note,
    )

    emotional_arc = [
        {"sec": sc.start_sec, "phase": sc.phase, "intensity": sc.emotion_intensity}
        for sc in scenes
    ]
    engagement_analysis = {
        "target_audience": "Instagram Reels stylized vector / Spider-Verse & emotional story viewers",
        "visual_style": vstyle,
        "hook_window_sec": hook_end,
        "outro_song_window_sec": outro_dur,
        "twist_position_pct": round((twist_start / total_dur) * 100, 1),
        "lyrics_used": lyrics.status in {"found_synced", "found_plain"},
        "lyrics_status": lyrics.status,
        "is_famous_song": is_famous_song,
        "themes": lyrics.themes,
        "voiceover_words": len(" ".join(sc.narration for sc in scenes if sc.narration).split()),
        "retention_drivers": [
            "Pattern-interrupt hook with voiceover inside first 3 seconds",
            f"Stylized {vstyle.replace('_', ' ')} frames built for high scroll-stop contrast",
            "Song-aware imagery & lyric callbacks woven directly into the plot",
            "Clear twist reveal placed immediately before VO cuts out",
            f"Dedicated {outro_dur:.0f}s pure-song FULL VOLUME montage for saves & replays",
        ],
    }

    return StoryPlan(
        story_id=story_id,
        fingerprint=fingerprint,
        title=story_title,
        logline=f"Built around \"{song_title}\" by {song_artist} ({emo}, {vstyle.replace('_', ' ')}): {name_a}'s quiet memory turns into a twist just before the final {outro_dur:.0f}s full-volume drop.",
        emotion=emo,
        world_setting=world,
        hook_style=hook_style,
        twist_type=twist_type,
        duration_sec=total_dur,
        hook_line=hook_line,
        visual_hook=visual_hook,
        plot_twist=twist_text,
        generator="builtin",
        visual_style=vstyle,
        voiceover_script=voiceover_script,
        characters=characters,
        scenes=scenes,
        song_sync_plan=sync_plan,
        instagram_packaging=packaging,
        viewer_engagement_analysis=engagement_analysis,
        emotional_arc=emotional_arc,
    )


def _try_llm_story(
    *,
    settings: Settings,
    song_title: str,
    song_artist: str,
    song_duration_sec: float | None,
    lyrics: LyricsResult,
    video_duration_sec: float,
    outro_sec: float | None,
    emotion: str,
    world_setting: str,
    hook_style: str,
    twist_type: str,
    custom_theme: str,
    audience_hint: dict[str, Any] | None,
) -> StoryPlan | None:
    """Optionally generate a bespoke story via Gemini or OpenAI-compatible/Ollama API.

    Returns `None` if no LLM is configured or if the call fails/returns invalid JSON,
    allowing seamless fallback to the built-in autonomous story engine.
    """
    use_gemini = bool(settings.gemini_api_key)
    use_openai = bool(settings.openai_api_key or settings.story_llm_base_url)
    if not use_gemini and not use_openai:
        return None

    outro_start, total_dur, outro_dur = compute_outro_window(video_duration_sec, outro_sec)
    lyrics_snippet = (lyrics.plain_lyrics[:1600] if lyrics.plain_lyrics else "(Instrumental / no lyrics available)")
    system_prompt = (
        "You are an elite viral Instagram Reels anime & emotional short-story director. "
        "Respond ONLY with valid JSON matching the exact schema requested. "
        "Build a deeply moving, original story with real-life emotional details, a sharp 0-3s hook, "
        "a genuine plot twist RIGHT BEFORE the final song outro, and make the final "
        f"{outro_dur} seconds (from {outro_start}s to {total_dur}s) a pure emotional montage "
        "with is_song_outro=true and song_volume_pct=100. No placeholders."
    )
    user_payload = {
        "song": {"title": song_title, "artist": song_artist, "duration_sec": song_duration_sec},
        "lyrics_status": lyrics.status,
        "lyrics_excerpt": lyrics_snippet,
        "themes": lyrics.themes,
        "video_duration_sec": total_dur,
        "outro_start_sec": outro_start,
        "outro_duration_sec": outro_dur,
        "emotion": emotion,
        "world_setting": world_setting,
        "hook_style": hook_style,
        "twist_type": twist_type,
        "custom_theme": custom_theme,
        "audience_insights": audience_hint or {},
        "required_json_keys": [
            "title", "logline", "hook_line", "visual_hook", "plot_twist",
            "characters", "scenes", "instagram_packaging",
        ],
    }

    raw_text = ""
    generator_name = "builtin"
    try:
        with httpx.Client(timeout=35.0) as client:
            if use_gemini:
                model = settings.story_llm_model or "gemini-2.5-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={settings.gemini_api_key}"
                body = {
                    "contents": [{"parts": [{"text": system_prompt + "\n\n" + json.dumps(user_payload)}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
                }
                r = client.post(url, json=body)
                r.raise_for_status()
                raw_text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                generator_name = "gemini"
            else:
                base = (settings.story_llm_base_url or "https://api.openai.com/v1").rstrip("/")
                model = settings.story_llm_model or "gpt-4o-mini"
                headers = {"Content-Type": "application/json"}
                if settings.openai_api_key:
                    headers["Authorization"] = f"Bearer {settings.openai_api_key}"
                body = {
                    "model": model,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(user_payload)},
                    ],
                }
                r = client.post(f"{base}/chat/completions", headers=headers, json=body)
                r.raise_for_status()
                raw_text = r.json()["choices"][0]["message"]["content"]
                generator_name = "openai_compatible"
    except Exception:
        return None

    try:
        data = json.loads(raw_text)
        chars = [
            CharacterProfile(
                name=str(c["name"]),
                role=str(c.get("role", "Character")),
                visual_description=str(c["visual_description"]),
                emotional_trait=str(c.get("emotional_trait", "")),
            )
            for c in data["characters"]
        ]
        scenes = [
            StoryScene(
                scene_index=i + 1,
                phase=str(sc.get("phase", "build")),
                start_sec=round(float(sc["start_sec"]), 2),
                end_sec=round(float(sc["end_sec"]), 2),
                duration_sec=round(float(sc["end_sec"]) - float(sc["start_sec"]), 2),
                is_song_outro=bool(sc.get("is_song_outro", False)),
                emotion_intensity=int(sc.get("emotion_intensity", 7)),
                narration=str(sc.get("narration", "")),
                on_screen_text=str(sc.get("on_screen_text", "")),
                anime_visual_prompt=str(sc.get("anime_visual_prompt", "")),
                camera_motion=str(sc.get("camera_motion", "slow push-in")),
                audio_cue=str(sc.get("audio_cue", "song underscore")),
                song_volume_pct=int(sc.get("song_volume_pct", 100 if sc.get("is_song_outro") else 40)),
                lyric_cue=sc.get("lyric_cue"),
            )
            for i, sc in enumerate(data["scenes"])
        ]
        pkg_raw = data["instagram_packaging"]
        packaging = InstagramPackaging(
            caption=str(pkg_raw["caption"]),
            pinned_comment=str(pkg_raw["pinned_comment"]),
            hashtags=[str(h) for h in pkg_raw.get("hashtags", [])],
            cover_frame_prompt=str(pkg_raw["cover_frame_prompt"]),
            loop_note=str(pkg_raw.get("loop_note", "")),
        )
        song_offset = round(song_duration_sec - total_dur, 2) if song_duration_sec and song_duration_sec > total_dur + 3.0 else 0.0
        sync_plan = SongSyncPlan(
            song_title=song_title,
            song_artist=song_artist,
            song_duration_sec=song_duration_sec,
            video_duration_sec=total_dur,
            song_start_offset_sec=song_offset,
            outro_start_sec=outro_start,
            outro_end_sec=total_dur,
            outro_duration_sec=outro_dur,
            intro_volume_pct=28,
            build_volume_pct=46,
            twist_drop_sec=max(0.0, outro_start - 5.0),
            outro_volume_pct=100,
            sync_strategy="tail_align_to_song_climax" if song_offset > 0 else "start_to_end_full_track",
            ending_lyrics=lyrics.key_lines[-2:],
        )
        fp = hashlib.sha256(f"{song_title}|{emotion}|{world_setting}|{data['title']}".encode()).hexdigest()[:16]
        sid = f"story_{uuid.uuid4().hex[:12]}"
        for sc in scenes:
            sc.voiceover_volume_pct = 0 if sc.is_song_outro else 100
            sc.voiceover_delivery = _voiceover_delivery_for(sc.phase)
            sc.storyboard_url = f"/storyboard/{sid}/{sc.scene_index}.svg"
        return StoryPlan(
            story_id=sid,
            fingerprint=fp,
            title=str(data["title"]),
            logline=str(data["logline"]),
            emotion=normalize_emotion(emotion),
            world_setting=normalize_world(world_setting),
            hook_style=hook_style,
            twist_type=twist_type,
            duration_sec=total_dur,
            hook_line=str(data["hook_line"]),
            visual_hook=str(data["visual_hook"]),
            plot_twist=str(data["plot_twist"]),
            generator=generator_name,
            visual_style="spider_vector",
            voiceover_script=_format_voiceover_script(scenes),
            characters=chars,
            scenes=scenes,
            song_sync_plan=sync_plan,
            instagram_packaging=packaging,
            viewer_engagement_analysis={"generator": generator_name, "lyrics_status": lyrics.status},
            emotional_arc=[{"sec": sc.start_sec, "phase": sc.phase, "intensity": sc.emotion_intensity} for sc in scenes],
        )
    except Exception:
        return None


def generate_story(
    *,
    settings: Settings,
    song_title: str,
    song_artist: str,
    song_duration_sec: float | None,
    lyrics: LyricsResult,
    video_duration_sec: float = 60.0,
    outro_sec: float | None = None,
    emotion: str | None = None,
    world_setting: str | None = None,
    hook_style: str | None = None,
    twist_type: str | None = None,
    visual_style: str = "spider_vector",
    song_genre: str = "",
    is_famous_song: bool = False,
    custom_theme: str = "",
    audience_hint: dict[str, Any] | None = None,
    avoid_fingerprints: set[str] | None = None,
    rng: random.Random | None = None,
) -> StoryPlan:
    """Generate a timed emotional vector/anime story synchronized to a song & lyrics."""
    chooser = rng or random
    emo = normalize_emotion(emotion or lyrics.detected_emotion)
    world = normalize_world(world_setting or chooser.choice(WORLD_SETTINGS))
    hook = hook_style if hook_style in HOOK_STYLES else chooser.choice(HOOK_STYLES)
    twist = twist_type if twist_type in TWIST_TYPES else chooser.choice(TWIST_TYPES)
    vstyle = normalize_visual_style(visual_style)

    llm_plan = _try_llm_story(
        settings=settings,
        song_title=song_title,
        song_artist=song_artist,
        song_duration_sec=song_duration_sec,
        lyrics=lyrics,
        video_duration_sec=video_duration_sec,
        outro_sec=outro_sec,
        emotion=emo,
        world_setting=world,
        hook_style=hook,
        twist_type=twist,
        custom_theme=custom_theme,
        audience_hint=audience_hint,
    )
    if llm_plan is not None:
        return llm_plan

    return _build_builtin_story(
        song_title=song_title,
        song_artist=song_artist,
        song_duration_sec=song_duration_sec,
        lyrics=lyrics,
        video_duration_sec=video_duration_sec,
        outro_sec=outro_sec,
        emotion=emo,
        world_setting=world,
        hook_style=hook,
        twist_type=twist,
        visual_style=vstyle,
        song_genre=song_genre,
        is_famous_song=is_famous_song,
        custom_theme=custom_theme,
        avoid_fingerprints=avoid_fingerprints,
        rng=chooser,
    )
