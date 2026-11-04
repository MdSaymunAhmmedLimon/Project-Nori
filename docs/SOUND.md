# Interaction sound

`static/webapp/sound.js` synthesizes short cues with the browser's Web Audio API.
There are no audio downloads, external services, or extra dependencies. Sound is
enabled by default, but no audio context is created until a trusted interaction.
The header's **Sound effects** speaker button mutes/unmutes it independently of
the Appearance setting. Its pressed state, icon, and tooltip reflect the choice.
The preference is saved as `nori-sound` and synchronized across tabs and navigation.
Unavailable storage still allows an in-page choice; browsers without Web Audio
keep working and disable the sound button.

| Interaction | Sound |
| --- | --- |
| Ordinary button or tab press | Soft tactile tap |
| Primary action | A deeper, rounded press |
| Link | A short rising pluck |
| Field tap or keyboard focus | A light tick |
| Checkbox/radio on or off | Rising pair or falling tone |
| Select/date/color choice | A bright selection click |
| Workspace or page navigation | A filtered swish |
| Dialog, disclosure, mobile menu | Rising open / falling close |
| User-triggered list or panel replacement | Soft result tick |
| Fare review | Two-note fare chime |
| Coupon applied or trip completed | Short ascending chord |
| Trip starts / milestone / notice | Launch tone / notification pair |
| Invalid input or reported error | Low descending cue |
| Destructive control press | Low, neutral tap |

Presses report activation, never a successful payment or booking. Outcome sounds
come from the existing application scene hooks. Panel updates use `NoriUI.change`;
identical polling responses, background counters, typing, and map/GPS changes do
not generate repeated cues. Decorative hover/scroll entrances stay silent.
Dialogs and disclosures retain their native focus, Escape, and click behavior.
No action waits for playback, and normal navigation is never delayed to finish
a sound. Cross-document audio can end when the old page unloads; the next page
waits for a gesture again.

The audio graph uses soft envelopes, a conservative master level, and a compressor.
Low-pass filtering softens the high frequencies. Presses vary slightly in tuning
(at most five cents) and intensity, and fast repeated taps soften further.
Chimes retain their intended intervals; volume variation never exceeds the
original cue level.
Press and transition sounds have separate, bounded lanes. New cues fade out the
previous sound in that lane; related updates are coalesced by priority, so a
single state change does not trigger a sound for every animated child. Muting,
page exit, and hiding the document silence active and scheduled audio. Resume
callbacks cannot replay an old queue. Sound remains independently controllable
when device reduced motion disables visual animation.
For an already activated audio context, unmuting from another tab, returning to
the visible page, or restoring it from the Back cache restores the output level
without another click. These lifecycle events never create a new audio context
and still respect mute.

```powershell
.venv/Scripts/python.exe scripts/browser_sound_check.py
.venv/Scripts/python.exe scripts/browser_motion_check.py
```

The sound check instruments real oscillators and samples the output graph. It
covers audible nonzero output, distinct cue frequencies, activation deduplication,
keyboard/dialog behavior, first-touch playback and label deduplication, a real fare API response, quiet typing, disabled
controls, mute cleanup, persistence, cross-tab sync, audible output after unmute
and visibility/Back-cache restoration, reduced motion, narrow
headers, and unavailable-audio fallback. Header screenshots are saved under
`artifacts/sound/`.

Browser guidance: [Web Audio best practices](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API/Best_practices)
and [AudioContext resume](https://developer.mozilla.org/en-US/docs/Web/API/AudioContext/resume).
