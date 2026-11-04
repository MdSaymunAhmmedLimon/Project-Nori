# Interaction motion

`cinema.css` supplies the shared dark palette. `motion.css` owns interaction
timings and native CSS transitions; `cinema.js` supplies finite, interruptible
interaction effects. `transitions.js` handles synchronous rendering with animated
exits, replacements, and layout changes. No runtime animation library is needed.

The header's **Appearance** selector offers **3D**, **2D**, **Calm**, and **Off**.
The choice is saved in this browser, applied before the first render, and shared
between open tabs. It survives ordinary navigation, reloads, and Back/Forward.

**3D** uses dimensional icons, shaded vehicle illustrations, perspective turns,
and depth effects. **2D** uses flat outline icons, solid icon tiles, side-profile
vehicle drawings, and smooth slides/fades without perspective. **Calm** uses the
flat artwork with shorter fades; **Off** uses flat artwork without animation.
Device reduced-motion preferences suppress animation while still allowing users
to choose either icon style. Changes cancel in-flight CSS and JS effects, leaving
forms, routes, selected vehicles, and other application state intact.

`depth.css` adds the shared dimensional finish: raised icon tiles, two-tone SVG
glyphs, illustrated vehicle bodies with shaded sides, and consistent hover,
keyboard-focus, selection, and press feedback. The icons are local SVG/CSS assets;
there are no extra image requests, dependencies, or continuous animation loops.
`flat.css` supplies the flat appearance and compact native selector. Vehicle SVGs
contain both illustrations, so switching needs no image request or layout change.
`delight.css` adds decorative 3D finishes: aurora backgrounds, a gradient hero
title, glass edges with a single interaction-triggered light sweep, vehicle-colored
spotlights and selection rings, a holographic wallet, and a perforated fare ticket.
These use CSS only; they add no application actions, API requests, or persistent state.
Light sweeps run once on hover, keyboard focus, or a shortcut press. Calm, Off,
and device reduced-motion settings suppress them; 2D keeps the simpler surfaces.
Forced-color and print modes remove decorative overlays and retain readable text.
Surfaces use a tiny, cached local SVG grain tile, soft contact shadows, and
consistent light from above. Vehicle shadows and a dotted pickup-to-destination
connector ground the booking UI. Shorter press rebounds and shallower panel
turns keep 3D movement restrained while retaining visible depth.
The extra light layer in `effects.js`/`effects.css` adds pointer-following card
illumination and up to five pixels of vehicle-art parallax while keeping text
and controls stationary. Keyboard focus uses a centered light. The home hero
has a finite mint/violet atmospheric entrance, fare cards receive a brief edge
glow, and real map routes receive a single travelling highlight over the intact
route line. Map movement cancels that highlight; it never represents a driver.
Selecting a vehicle adds a brief halo in that vehicle's accent color, including
touch and keyboard selection. Confirmed bookings and trip milestones get a short
light sweep beneath the trip heading; completed trips use a mint, violet, and
gold finish. These follow real rendered trip states, never replay for unchanged
polls, and do not appear as success feedback on cancelled trips. Each effect
replaces its previous run and cleans up on completion, navigation, or a preference
change. Text, focus, and native controls keep their positions throughout.
There is no idle animation loop or extra audio, data request, or stored setting.
These enhancements follow the existing 3D preference and stop for reduced
motion, forced colors, hidden pages, and printing. Transient overlays are inert,
excluded from animation snapshots, and removed after completion or cancellation.
`sound.js` adds locally synthesized press and transition cues with a separate,
persistent mute button. See [Interaction sound](SOUND.md) for the cue mapping,
browser activation behavior, and verification.
Navigation and shortcut icons tilt slightly during cinematic interactions. The mobile menu icon changes to a close
symbol while expanded. Forced-color mode preserves readable control outlines.
Large panel replacements rotate through perspective: the outgoing panel recedes
and turns away while the new one comes forward and settles flat. Workspace tabs
reverse the rotation when navigating back through the tab order, including browser
Back. Native page transitions also turn in depth; dialogs rise from behind the
page with a 3D tilt, disclosures unfold, and interactive cards tilt on hover.
3D is also the default for list replacements, search results, notifications,
wallet updates, saved-place changes, counters, and short labels. Small values roll
on the X axis; lists lift from depth; their outgoing visuals tilt away. Automatic
field values briefly tilt when the field is not being edited. Typing cancels
in-flight field motion so the caret stays stationary.

3D transitions use `perspective`, `translate3d`, and X/Y rotation, with a visible
viewport pivot for tall panels. They run for 280–560 ms and release their transforms
after finishing. Button presses, selection changes, the navigation indicator,
loading indicators, table rows, and scheduling fields use the same 3D language.
Layout measurements use untransformed dimensions, and interrupted
panels resume from the displayed pose. No permanent perspective ancestor is added
around fixed navigation, maps, or toasts. Calm mode uses fades; off and device
reduced-motion modes disable the transitions.

## Interaction coverage

- Inputs animate their border, focus ring, background, label, and placeholder.
  Text and the caret stay stationary while typing; invalid fields retain native
  browser validation and receive a restrained visual cue.
- Buttons, ordinary links, tabs, disclosures, select controls, radio/checkbox
  tiles, and dynamic search options share a floating press. Mouse/touch down
  tilts toward the contact point and holds a compressed pose; release lifts the
  surface and settles it with a short spring. Enter, Space, and assistive clicks
  receive equivalent feedback, while Tab raises the focused control without
  activating it. Text inputs keep their caret stationary and lift their focus shadow.
  Primary controls add a tilted click wave, removed when it finishes or is interrupted.
  Pointer cancellation, dragging/scrolling, blur, navigation, and preference changes
  clear held effects. No pointer capture or prevented native events are needed.
- Cards, icons, selection tiles, toggles, and navigation links share hover and
  selection timings. Hover lift is limited to devices with a precise pointer.
- The workspace highlight turns in depth between destinations, including the mobile
  navigation bar. Section content enters gently while the active state changes
  immediately. The old section fades away as the new section appears, and the
  workspace height eases between them. Resizing recalculates the indicator.
- Native disclosures expand and collapse using `::details-content` where
  supported; other browsers receive a content entrance. Scheduling fields
  expand/collapse while the application immediately updates required/disabled.
- Native dialogs animate both opening and closing, including the backdrop,
  where discrete transitions are supported. Focus restoration, Escape, and
  application close guards remain native. Other browsers get an entrance effect.
- Dynamic history, wallet, saved places, search results, notifications, insights,
  and other lists turn in depth and animate changes in height. Removed
  rows tilt away while surrounding content settles into place. Identical polling
  responses do not replay animation, including HTML with normalized entities.
  Chat entrances target newly added messages only.
- Fare reviews, coupons, trip milestones, completion, notices, mobile menus,
  and connectivity feedback receive matching entrances and exits. Loading states,
  button labels, counters, and statuses follow the same transition system.
  Buttons use one inset 3D loading indicator so their labels and neighbouring
  controls stay in place while a request is in flight.
- Automatic input updates, such as wallet presets or choosing a saved address,
  receive a brief tilt and background highlight. Typed text and the caret do not move.
- Loaded pages and their visible surfaces settle in with perspective entrances;
  cards turn forward with a small overshoot. Links, redirects, and form
  submissions are never intercepted or delayed for an exit animation.

Controls use 160–240 ms transitions, held presses take 120 ms, floating releases
take 360 ms, panels around 480 ms, and page entrances
up to 560 ms. Dynamic lists stagger at most six items, with a maximum 140 ms
delay. The shared easing curve is `cubic-bezier(.22, 1, .36, 1)`.

An interrupted effect resumes from its current visual state rather than queuing
another complete animation. Offscreen content and map/GPS updates do not receive
generic scene effects. Tracked effects stop when the document is hidden.

Content changes apply immediately through `NoriUI.html`, `text`, `hide`, `value`,
or a grouped `change(node, callback)`. Listener binding, disabled/required states,
focus, and API operations never wait for an animation. Before/after reads are
batched per frame. In-flight panel sizes are retargeted when a response arrives.
Equal HTML is still rebuilt because existing renderers bind listeners afterward.

Outgoing visuals are short-lived, inert, pointer-transparent snapshots, clipped
to the viewport. A closed shadow tree isolates them from application selectors
and observers, including ID lookups. A shared stylesheet preserves their appearance;
named fields, passwords, hidden inputs, and live-region attributes are removed.
Asset URLs retain each source stylesheet's base URL, so textures and fonts also
load correctly inside snapshots on nested application routes.
They are removed after the effect, on interruption, when
scrolling/resizing, on opening a modal, and when changing motion preferences.
Dialogs use their native top-layer transitions instead of snapshots. Hidden
controls leave the interactive/accessibility tree immediately. Very large and
offscreen regions skip snapshots to avoid unnecessary cloning.

The **Appearance** selector changes both icons and transitions. The preference
persists locally under `nori-motion`. The operating system's reduced-motion
setting always takes precedence, including when it changes while the app is open.
Changes also synchronize across open tabs. Calm mode uses short fades and a
stationary navigation highlight, without press scaling or click waves.
The 3D option retains the internal `cinematic` value for compatibility; 2D is
stored as `flat`. Existing `calm` and `off` choices remain valid. Invalid stored
values fall back to 3D; blocked browser storage allows an in-page choice.
Reduced mode disables CSS animation, Web Animations, and smooth programmatic
scrolling. Dialog focus, keyboard navigation, form submission, and safety actions
do not wait for visual effects. Unsupported CSS enhancements fall back to native
controls; underlying content never depends on JavaScript animation to be visible.

## Verification

```powershell
.venv/Scripts/python.exe scripts/browser_motion_check.py
.venv/Scripts/python.exe scripts/browser_effects_check.py
.venv/Scripts/python.exe scripts/browser_coupons_check.py
```

The dedicated check covers focus transitions, held mouse/keyboard/touch activation,
floating releases, touch cancellation, native touch selection, ordinary links, rapid
navigation, selection controls, disclosures, scheduling, dialog focus restoration,
panel exits and height changes, API-backed filter results and saved-place deletion,
automatic field updates, inert snapshot cleanup, unchanged polling data,
3D/2D artwork and rendered motion, saved choices across reloads and tabs,
calm/off/device-reduced preferences, ordinary navigation, and 1440/390/320px
layouts. Screenshots are written to `artifacts/motion/`.
Set `NORI_MOTION_VIDEO=1` to also record `interactions.webm`; this optional mode
requires Playwright's ffmpeg binary. CI runs the assertions without video.

The effects check also follows a real booking and cancellation and a driver's
trip through completion. It checks native mouse, arrow-key, and touch vehicle
selection, effect cleanup, unchanged polling, local asset responses, and browser
errors. Its screenshots, including the vehicle-selection glow, are saved to
`artifacts/effects/`. Browser checks use a disposable database and local routing
fixtures; they do not contact production services.

References: [Web Animations API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Animations_API),
[prefers-reduced-motion](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion),
[native disclosure transitions](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Selectors/::details-content),
[discrete transitions](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/transition-behavior).
