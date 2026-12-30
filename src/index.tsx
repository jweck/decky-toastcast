import {
  ButtonItem, ConfirmModal, DropdownItem, Field, Navigation, PanelSection, PanelSectionRow,
  Router, SliderField, ToggleField, showModal, staticClasses,
} from "@decky/ui";
import { addEventListener, callable, definePlugin, removeEventListener, routerHook, toaster } from "@decky/api";
import { ReactNode, useEffect, useRef, useState } from "react";
import { FaBell, FaBellSlash, FaChevronDown, FaChevronRight, FaExclamationTriangle, FaFutbol, FaHockeyPuck, FaNewspaper } from "react-icons/fa";

interface Option { id: string; name: string }
interface Badge { code: string; color: string; second: string; text: string }
interface Club extends Option { badge: Badge | null }
interface Team extends Option { league: string }
interface NewsChoice { enabled: boolean; feed: string }
interface Settings {
  optional: boolean;
  teams: Team[];
  leagues: Record<string, string>;
  cups: boolean;
  lead_minutes: number;
  alerts: Record<string, Record<string, boolean>>;
  news: { interval: number; sources: Record<string, NewsChoice> };
  warnings: { enabled: boolean; country: string; state: string; district: string; level: string; language: string; banner: boolean };
}
interface Country extends Option { state_label: string; district_label: string; states: Option[]; districts: Option[]; languages: Option[] }
interface Sport extends Option { cups: boolean; leagues: Option[]; alerts: Option[] }
interface NewsSource extends Option { language: string; label: string; feeds: Option[] }
interface Options {
  sports: Sport[]; news: NewsSource[]; levels: Option[]; countries: Country[];
}
interface Warnings {
  checked: number | null; failed: boolean; warnings: { id: string; title: string; detail: string }[];
}
type Patch = Partial<Omit<Settings, "news" | "alerts" | "warnings">> & {
  alerts?: Record<string, Record<string, boolean>>;
  news?: { interval?: number; sources?: Record<string, Partial<NewsChoice>> };
  warnings?: Partial<Settings["warnings"]>;
};
interface Match { id: string; state: "pre" | "in" | "post"; start: number; clock: string; text: string; badges: Badge[]; sport: string }
interface Story { id: string; title: string; summary: string; link: string; published: number; source: string }
interface Alert { kind: string; title: string; body: string; link?: string; badges?: Badge[]; sport?: string; severity?: string; banner?: boolean; story?: Story }

const getOptions = callable<[], Options>("get_options");
const getSettings = callable<[], Settings>("get_settings");
const updateSettings = callable<[Patch], Settings>("update_settings");
const detectRegion = callable<[string, string], Settings>("detect_region");
const getTeams = callable<[string], Club[]>("get_teams");
const getMatches = callable<[], { matches: Match[]; error: string }>("get_matches");

const getNews = callable<[], Story[]>("get_news");
const getWarnings = callable<[], Warnings>("get_warnings");

const setActive = callable<[boolean], void>("set_active");

const TOASTS_OFF = "In Steam Settings > Notifications, set \"Show Notification Toasts\" to \"Anytime\".";

// Steam drops normal toasts, always or during games, when one of these is set.
// If Steam ever renames them, ToastCast keeps working instead of stopping for good.
function toastsOn() {
  const settings = (window as any).settingsStore?.clientSettings;
  return !settings?.disable_all_toasts && !settings?.disable_toasts_in_game;
}

function openNotificationSettings() {
  Navigation.Navigate("/settings/notifications");
  Navigation.CloseSideMenus();
}

// Steam reports when nobody has used the device for a while (1 is active, 2 is idle).
// It is not certain that every controller counts as use during a game, so a running game
// always counts as active. Without a report, ToastCast keeps working.
let idle = false;
const userActive = () => !idle || !!Router.MainRunningApp;

function watchActivity(changed: () => void) {
  try {
    const registration = SteamClient.WebChat.RegisterForComputerActiveStateChange((state) => {
      idle = state === 2;
      changed();
    });
    return () => registration.unregister();
  } catch {
    return () => {};
  }
}

// Tells the backend to stop or go on: it runs only while toasts are on and someone is there.
// Says so once each time toasts get switched off.
function watch() {
  let reported: boolean | undefined;
  let announced = false;
  const check = () => {
    const on = toastsOn();
    if (on) announced = false;
    else if (!announced) {
      announced = true;
      // Steam still shows critical toasts, so this one gets through.
      toaster.toast({
        title: "ToastCast has stopped", body: TOASTS_OFF, logo: picture(<FaBellSlash />),
        duration: 15000, critical: true, onClick: openNotificationSettings,
      });
    }
    const active = on && userActive();
    if (active !== reported) setActive(active).then(() => { reported = active; }).catch(() => {});
  };
  const stopActivity = watchActivity(check);
  check();
  const timer = setInterval(check, 3000);
  return () => { clearInterval(timer); stopActivity(); };
}

const toOptions = (items: Option[]) => items.map((i) => ({ data: i.id, label: i.name }));

const clock = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });

const when = (m: Match) => m.state === "in" ? `LIVE ${m.clock}` : m.state === "post" ? "Finished" : clock(m.start);

// One icon and colour per category, the same in alerts and in the menu.
const ICONS: Record<string, ReactNode> = {
  warning: <FaExclamationTriangle color="#ff9f1a" />,
  news: <FaNewspaper color="#4aa8ff" />,
  soccer: <FaFutbol color="#5fd068" />,
  hockey: <FaHockeyPuck color="#5fd068" />,
};

// A club's two colours and short code. It must not imitate the crest.
const TeamBadge = ({ badge, small }: { badge: Badge; small?: boolean }) => (
  <div style={{
    display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, boxSizing: "border-box",
    width: small ? "34px" : "42px", height: small ? "18px" : "28px", borderRadius: "4px",
    background: badge.color, color: badge.text, borderBottom: `3px solid ${badge.second}`,
    boxShadow: "0 0 0 1px rgba(255, 255, 255, 0.35)", fontWeight: 700, lineHeight: 1,
    fontSize: small ? (badge.code.length > 3 ? "10px" : "11px") : (badge.code.length > 3 ? "13px" : "16px"),
  }}>
    {badge.code}
  </div>
);

const Badges = ({ badges }: { badges: Badge[] }) => (
  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "3px" }}>
    {badges.map((b, i) => <TeamBadge key={i} badge={b} small={badges.length > 1} />)}
  </div>
);

// The large picture beside the text of a toast.
const picture = (icon: ReactNode) => (
  <div style={{ display: "flex", alignItems: "center", justifyContent: "center", width: "100%", height: "100%", fontSize: "32px" }}>
    {icon}
  </div>
);

const BANNER_SECONDS = 30;
const TIMER_SOUND = 27; // Steam's "timer expired", unlike the usual toast sound
let banners: Alert[] = [];
let bannersChanged = () => {};

function showBanner(alert: Alert) {
  banners = [...banners, alert];
  bannersChanged();
}

const DRAW_ONLY = 1; // like toasts: the game keeps the controller
const TAKE_CONTROLLER = 2; // like Steam's own menus

// Asks Steam to draw its window over the running game. Returns the function that ends it.
function drawOverGame(level = DRAW_ONLY) {
  const name = `ToastCast ${level}`;
  try {
    const store = (Router as any).WindowStore?.GamepadUIMainWindowInstance?.CompositionStateStore;
    store.AddMinimumCompositionStateRequest(level, name);
    return () => { try { store.RemoveMinimumCompositionStateRequest(level, name); } catch { /* window closed */ } };
  } catch {
    return () => {}; // the toast still arrives
  }
}

function BannerView({ alert, done }: { alert: Alert; done: () => void }) {
  useEffect(() => {
    const release = drawOverGame();
    const timer = setTimeout(done, BANNER_SECONDS * 1000);
    return () => { clearTimeout(timer); release(); };
  }, [alert]);
  return (
    <div style={{
      position: "fixed", top: 0, left: 0, right: 0, zIndex: 7100, pointerEvents: "none", boxSizing: "border-box",
      display: "flex", alignItems: "center", gap: "2vw", padding: "2.2vh 4vw", background: "#b00020", color: "#ffffff",
      borderBottom: "4px solid #ffffff", boxShadow: "0 6px 24px rgba(0, 0, 0, 0.6)",
    }}>
      <FaExclamationTriangle style={{ fontSize: "8vh", flexShrink: 0 }} />
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: "4.6vh", lineHeight: 1.2, fontWeight: 700 }}>{alert.title.replace(/^🚨\s*/u, "")}</div>
        <div style={{
          fontSize: "3.4vh", lineHeight: 1.3, overflow: "hidden",
          display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical",
        }}>{alert.body}</div>
        <div style={{ fontSize: "2.6vh", lineHeight: 1.4 }}>Follow the official instructions. Details are in ToastCast.</div>
      </div>
    </div>
  );
}

// Lives outside the menu, so it can appear at any time. Several warnings follow each other.
function Banner() {
  const [, redraw] = useState(0);
  useEffect(() => {
    bannersChanged = () => redraw((n) => n + 1);
    bannersChanged();
    return () => { bannersChanged = () => {}; };
  }, []);
  const [alert] = banners;
  return alert ? <BannerView alert={alert} done={() => { banners = banners.slice(1); bannersChanged(); }} /> : null;
}

// The summary comes with the feed, so reading it needs no website and no cookie notice.
function StoryWindow({ story, closeModal }: { story: Story; closeModal?: () => void }) {
  useEffect(() => drawOverGame(TAKE_CONTROLLER), []);
  return (
    <ConfirmModal closeModal={closeModal} strTitle={story.title}
      strDescription={<>
        <div>{story.summary || "This story comes without a summary."}</div>
        <div style={{ marginTop: "1em", opacity: 0.7 }}>{story.source}, {clock(story.published)}</div>
      </>}
      strOKButtonText="Close" onOK={closeModal} onCancel={closeModal} strMiddleButtonText="Open full article"
      onMiddleButton={() => { closeModal?.(); Navigation.NavigateToExternalWeb(story.link); }} />
  );
}
const showStory = (story: Story) => { showModal(<StoryWindow story={story} />); };

function showAlert(alert: Alert) {
  const warning = alert.kind === "warning";
  const link = alert.link;
  const serious = alert.severity === "Extreme" || alert.severity === "Severe";
  if (alert.banner) showBanner(alert);
  // Always the toast too: the banner depends on parts of Steam that can change.
  toaster.toast({
    title: alert.title,
    body: alert.body,
    logo: picture(warning ? ICONS.warning : alert.kind === "news" ? ICONS.news
      : alert.badges?.length ? <Badges badges={alert.badges} /> : ICONS[alert.sport ?? "soccer"]),
    duration: serious ? 30000 : warning ? 15000 : 8000,
    critical: warning,
    ...(serious && { sound: TIMER_SOUND }),
    onClick: alert.story ? () => showStory(alert.story!) : link ? () => Navigation.NavigateToExternalWeb(link) : undefined,
  });
}

// Which groups are open. Kept here, because Decky can rebuild the menu at any time.
const groups: Record<string, boolean> = {};

// A row that shows the current choice and opens the settings behind it.
// Until the user opens or closes it, it is open only when something still has to be chosen.
function Group({ id, name, summary, icon, needed = false, children }: {
  id: string; name: string; summary: string; icon?: ReactNode; needed?: boolean; children: ReactNode;
}) {
  const [, redraw] = useState(0);
  const open = groups[id] ?? needed;
  const toggle = () => { groups[id] = !open; redraw((n) => n + 1); };
  return (
    <>
      <PanelSectionRow>
        <Field focusable highlightOnFocus label={name} description={summary} icon={icon} onClick={toggle}>
          {open ? <FaChevronDown /> : <FaChevronRight />}
        </Field>
      </PanelSectionRow>
      {open && children}
    </>
  );
}

const nameOf = (items: Option[] | undefined, id: string) => items?.find((i) => i.id === id)?.name ?? "";

// Steam knows the country of the internet connection. The backend finds the state.
async function askForRegion() {
  const country = await (window as any).SteamClient?.User?.GetIPCountry?.().catch(() => "");
  return detectRegion(typeof country === "string" ? country : "", Intl.DateTimeFormat().resolvedOptions().timeZone ?? "");
}
let askedForRegion = false; // once per start, so a failed lookup does not repeat

function WarningsSection({ options, settings, change, reload }: {
  options: Options; settings: Settings["warnings"]; change: (patch: Patch) => void; reload: (s: Settings) => void;
}) {
  const country = options.countries.find((c) => c.id === settings.country);
  const [status, setStatus] = useState<Warnings>();
  const [locating, setLocating] = useState(false);
  const active = settings.enabled && !!settings.district;

  useEffect(() => {
    if (!settings.enabled || settings.country || askedForRegion) return;
    askedForRegion = true;
    setLocating(true);
    askForRegion().then(reload).catch(() => {}).finally(() => setLocating(false));
  }, [settings.enabled, settings.country]);

  useEffect(() => {
    setStatus(undefined);
    if (!active) return undefined;
    let current = true;
    const refresh = () => {
      getWarnings().then((s) => { if (current) setStatus(s); }).catch(() => { if (current) setStatus(undefined); });
    };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => { current = false; clearInterval(timer); };
  }, [active, settings.country, settings.district, settings.language]);

  const set = (warnings: Patch["warnings"]) => change({ warnings });
  const checked = status?.checked
    ? `Last checked ${new Date(status.checked * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "";
  const district = country?.district_label.toLowerCase();
  const state = country?.state_label.toLowerCase();

  return (
    <PanelSection title="Official warnings">
      <PanelSectionRow>
        <ToggleField label="Warning alerts" icon={ICONS.warning} checked={settings.enabled} onChange={(enabled) => set({ enabled })}
          description="An extra only. Do not rely on it: nothing arrives while you are away, or while the device is asleep or offline." />
      </PanelSectionRow>
      {settings.enabled && (
        <>
          {!active && (
            <PanelSectionRow>
              <Field focusable label="Not active yet" description={locating ? "Looking up your region..."
                : !country ? "Choose your country. More countries will follow."
                  : !settings.state ? `Choose your ${state}.` : `Choose your ${district}.`} />
            </PanelSectionRow>
          )}
          {active && status?.failed && (
            <PanelSectionRow>
              <Field focusable label="Warnings could not be updated" description={checked || "No check has worked yet"} />
            </PanelSectionRow>
          )}
          {active && status?.warnings.map((w) => (
            <PanelSectionRow key={w.id}><Field focusable label={w.title} description={w.detail} /></PanelSectionRow>
          ))}
          {active && !!status?.checked && !status.failed && !status.warnings.length && (
            <PanelSectionRow><Field focusable label="No warnings listed" description={checked} /></PanelSectionRow>
          )}
          <Group id="region" name="Region" needed={!active}
            summary={[nameOf(country?.districts, settings.district), nameOf(country?.states, settings.state), country?.name]
              .filter((n, i, all) => n && all.indexOf(n) === i).join(", ") || "Not chosen yet"}>
            <PanelSectionRow>
              <DropdownItem label="Country" strDefaultLabel="Choose a country" rgOptions={toOptions(options.countries)}
                selectedOption={country?.id ?? null} onChange={(o) => set({ country: o.data })} />
            </PanelSectionRow>
            {country && (
              <PanelSectionRow>
                <DropdownItem label={country.state_label} strDefaultLabel={`Choose a ${state}`} rgOptions={toOptions(country.states)}
                  selectedOption={settings.state || null} onChange={(o) => set({ state: o.data })} />
              </PanelSectionRow>
            )}
            {country && settings.state && (
              <PanelSectionRow>
                <DropdownItem label={country.district_label} strDefaultLabel={`Choose a ${district}`}
                  rgOptions={toOptions(country.districts.filter((d) => d.id.startsWith(settings.state)))}
                  selectedOption={settings.district || null} onChange={(o) => set({ district: o.data })} />
              </PanelSectionRow>
            )}
          </Group>
          <Group id="warnings" name="Warning options" summary={[nameOf(options.levels, settings.level),
            country && country.languages.length > 1 ? nameOf(country.languages, settings.language) : ""].filter(Boolean).join(", ")}>
            <PanelSectionRow>
              <DropdownItem label="Alert me for" rgOptions={toOptions(options.levels)} selectedOption={settings.level}
                onChange={(o) => set({ level: o.data })} />
            </PanelSectionRow>
            {country && country.languages.length > 1 && (
              <PanelSectionRow>
                <DropdownItem label="Language" description="The original text is used when there is no translation"
                  rgOptions={toOptions(country.languages)} selectedOption={settings.language}
                  onChange={(o) => set({ language: o.data })} />
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <ToggleField label="Banner for extreme warnings" checked={settings.banner} onChange={(banner) => set({ banner })}
                description="A large red bar over the game for 30 seconds. The game keeps running." />
            </PanelSectionRow>
            {settings.banner && (
              <PanelSectionRow>
                <ButtonItem layout="below" onClick={() => showAlert({
                  kind: "warning", severity: "Extreme", banner: true,
                  title: `TEST: Extreme warning: ${nameOf(country?.districts, settings.district) || "your region"}`,
                  body: "This is only a test. There is no real warning.",
                })}>Send a test banner</ButtonItem>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => showAlert({
                kind: "warning", severity: "Severe", title: `TEST: Severe warning: ${nameOf(country?.districts, settings.district) || "your region"}`,
                body: "This is only a test. There is no real warning.",
              })}>Send a test warning</ButtonItem>
            </PanelSectionRow>
          </Group>
        </>
      )}
    </PanelSection>
  );
}

function NewsSection({ options, settings, change }: {
  options: Options; settings: Settings["news"]; change: (patch: Patch) => void;
}) {
  const [stories, setStories] = useState<Story[]>([]);
  const chosen = JSON.stringify(settings.sources);
  const active = options.news.some((s) => settings.sources[s.id]!.enabled);
  useEffect(() => {
    if (!active) return undefined;
    let current = true;
    const refresh = () => { getNews().then((s) => { if (current) setStories(s); }).catch(() => {}); };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => { current = false; clearInterval(timer); };
  }, [active, chosen]);
  return (
    <PanelSection title="News">
      {active && (
        <Group id="headlines" name="Latest headlines" summary={stories.length ? `${stories.length} stories` : "None loaded yet"}>
          {stories.map((story) => (
            <PanelSectionRow key={`${story.source} ${story.id}`}>
              <Field focusable highlightOnFocus label={story.title} description={`${story.source}, ${clock(story.published)}`}
                onClick={() => showStory(story)} />
            </PanelSectionRow>
          ))}
        </Group>
      )}
      {options.news.map((source) => {
        const choice = settings.sources[source.id]!;
        const set = (patch: Partial<NewsChoice>) => change({ news: { sources: { [source.id]: patch } } });
        return (
          <Group key={source.id} id={`news ${source.id}`} name={source.name} icon={ICONS.news}
            summary={choice.enabled ? nameOf(source.feeds, choice.feed) : "Off"}>
            <PanelSectionRow>
              <ToggleField label={`${source.name} alerts`} description={`New headlines in ${source.language}`}
                checked={choice.enabled} onChange={(enabled) => set({ enabled })} />
            </PanelSectionRow>
            {choice.enabled && (
              <PanelSectionRow>
                <DropdownItem label={source.label} rgOptions={toOptions(source.feeds)}
                  selectedOption={choice.feed} onChange={(o) => set({ feed: o.data })} />
              </PanelSectionRow>
            )}
          </Group>
        );
      })}
      {active && (
        <Group id="news" name="News options" summary={`Every ${settings.interval} minutes`}>
          <PanelSectionRow>
            <DropdownItem label="Check every"
              rgOptions={[5, 15, 30, 60].map((n) => ({ data: n, label: `${n} minutes` }))}
              selectedOption={settings.interval} onChange={(o) => change({ news: { interval: o.data } })} />
          </PanelSectionRow>
        </Group>
      )}
    </PanelSection>
  );
}

// Teams of a league, loaded once per start. A failed load can be tried again.
const clubs: Record<string, Promise<Club[]>> = {};
const loadClubs = (league: string) => clubs[league] ??= getTeams(league).catch((error) => {
  delete clubs[league];
  throw error;
});

function SportGroup({ sport, settings, badges, change }: {
  sport: Sport; settings: Settings; badges: Record<string, Badge | null>; change: (patch: Patch) => void;
}) {
  const league = settings.leagues[sport.id]!;
  const followed = settings.teams.filter((t) => sport.leagues.some((l) => l.id === t.league));
  const names = followed.map((t) => t.name);
  return (
    <Group id={sport.id} name={sport.name} icon={ICONS[sport.id]}
      summary={names.length > 2 ? `${names[0]} + ${names.length - 1} more` : names.join(", ") || "Not followed"}>
      <PanelSectionRow>
        <DropdownItem label="League" rgOptions={toOptions(sport.leagues)} selectedOption={league}
          onChange={(o) => change({ leagues: { [sport.id]: o.data } })} />
      </PanelSectionRow>
      <TeamPicker key={`${league} ${followed.length}`} league={league}
        follow={(team) => change({ teams: [...settings.teams.filter((t) => t.id !== team.id), { id: team.id, name: team.name, league }] })} />
      {followed.map((t) => (
        <PanelSectionRow key={t.id}>
          <ButtonItem layout="below" label={t.name}
            icon={badges[t.id] ? <TeamBadge badge={badges[t.id]!} small /> : undefined}
            onClick={() => change({ teams: settings.teams.filter((x) => x.id !== t.id) })}>
            Unfollow
          </ButtonItem>
        </PanelSectionRow>
      ))}
      {!!followed.length && sport.cups && (
        <PanelSectionRow>
          <ToggleField label="Include cups" description="Domestic cups and continental competitions"
            checked={settings.cups} onChange={(cups) => change({ cups })} />
        </PanelSectionRow>
      )}
      {!!followed.length && (
        <Group id={`${sport.id} alerts`} name={`${sport.name} alerts`}
          summary={`${sport.alerts.filter((a) => settings.alerts[sport.id]![a.id]).length} of ${sport.alerts.length} on`}>
          {sport.alerts.map((a) => (
            <PanelSectionRow key={a.id}>
              <ToggleField label={a.name} checked={settings.alerts[sport.id]![a.id]!}
                onChange={(on) => change({ alerts: { [sport.id]: { [a.id]: on } } })} />
            </PanelSectionRow>
          ))}
        </Group>
      )}
    </Group>
  );
}

function TeamPicker({ league, follow }: { league: string; follow: (team: Club) => void }) {
  const [teams, setTeams] = useState<Club[]>([]);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setFailed(false);
    loadClubs(league)
      .then((t) => { if (current) setTeams(t); })
      .catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [league, attempt]);
  return (
    <PanelSectionRow>
      {failed ? (
        <ButtonItem layout="below" label="Teams could not load" onClick={() => setAttempt(attempt + 1)}>
          Try again
        </ButtonItem>
      ) : (
        <DropdownItem label="Follow a team" rgOptions={toOptions(teams)} selectedOption={null}
          strDefaultLabel={teams.length ? "Choose a team" : "Loading..."} disabled={!teams.length}
          onChange={(o) => { const team = teams.find((t) => t.id === o.data); if (team) follow(team); }} />
      )}
    </PanelSectionRow>
  );
}

function SportsSection({ options, settings, change }: {
  options: Options; settings: Settings; change: (patch: Patch) => void;
}) {
  const [badges, setBadges] = useState<Record<string, Badge | null>>({});
  const [live, setLive] = useState<{ matches: Match[]; error: string }>({ matches: [], error: "" });
  const [lead, setLead] = useState(settings.lead_minutes);
  const sliderTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const newest = settings.teams[settings.teams.length - 1];
  const followedLeagues = [...new Set(settings.teams.map((t) => t.league))].sort().join(" ");
  const sportOf = (league: string) => options.sports.find((s) => s.leagues.some((l) => l.id === league))?.id;
  const several = new Set(settings.teams.map((t) => sportOf(t.league))).size > 1;

  useEffect(() => {
    const refresh = () => { getMatches().then(setLive).catch(() => {}); };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, []);

  // Badges of the followed teams. Without one, the icon of the sport is shown instead.
  useEffect(() => {
    let current = true;
    followedLeagues.split(" ").filter(Boolean).forEach((id) => {
      loadClubs(id).then((teams) => {
        if (current) setBadges((known) => ({ ...known, ...Object.fromEntries(teams.map((c) => [c.id, c.badge])) }));
      }).catch(() => {});
    });
    return () => { current = false; };
  }, [followedLeagues]);

  const changeLead = (lead_minutes: number) => {
    setLead(lead_minutes);
    clearTimeout(sliderTimer.current);
    sliderTimer.current = setTimeout(() => change({ lead_minutes }), 400);
  };

  return (
    <PanelSection title="Sports">
      {live.error && <PanelSectionRow>{live.error}</PanelSectionRow>}
      {live.matches.map((m) => (
        <PanelSectionRow key={m.id}><Field focusable label={m.text}
          description={several ? `${when(m)} · ${nameOf(options.sports, m.sport)}` : when(m)}
          icon={m.badges.length ? <Badges badges={m.badges} /> : undefined} /></PanelSectionRow>
      ))}
      {!live.matches.length && !live.error && (
        <PanelSectionRow>{newest ? "No matches in the next 7 days." : "Open a sport to follow a team."}</PanelSectionRow>
      )}
      {options.sports.map((sport) => (
        <SportGroup key={sport.id} sport={sport} settings={settings} badges={badges} change={change} />
      ))}
      {newest && (
        <Group id="reminder" name="Reminder and test" summary={`${lead} minutes before`}>
          <PanelSectionRow>
            <SliderField label="Remind me before (minutes)" value={lead}
              min={5} max={60} step={5} showValue onChange={changeLead} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem layout="below" onClick={() => showAlert({
              kind: "goal", title: `TEST: GOAL! ${newest.name}`, body: `${newest.name} 1-0 Test Team. This is only a test.`,
              badges: badges[newest.id] ? [badges[newest.id]!] : [], sport: sportOf(newest.league),
            })}>Send a test goal</ButtonItem>
          </PanelSectionRow>
        </Group>
      )}
    </PanelSection>
  );
}

function Content() {
  const [on, setOn] = useState(toastsOn);
  useEffect(() => {
    const timer = setInterval(() => setOn(toastsOn()), 1000);
    return () => clearInterval(timer);
  }, []);
  if (on) return <Main />;
  return (
    <PanelSection title="ToastCast has stopped">
      <PanelSectionRow>
        <Field focusable label="Toast notifications are not fully on"
          description={`ToastCast only works when Steam may show toasts at any time, also during games. No alerts arrive until then. ${TOASTS_OFF}`} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={openNotificationSettings}>Open notification settings</ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

// Decky can take the menu apart at any time, even while a dropdown is open. So every choice
// goes to the saved settings at once and none lives only in this component.
function Main() {
  const [options, setOptions] = useState<Options>();
  const [settings, setSettings] = useState<Settings>();
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([getOptions(), getSettings()])
      .then(([o, s]) => { setOptions(o); setSettings(s); })
      .catch(() => setError("ToastCast could not load. Try restarting Decky."));
  }, []);

  if (error && !settings) return <PanelSection><PanelSectionRow>{error}</PanelSectionRow></PanelSection>;
  if (!options || !settings) return <PanelSection><PanelSectionRow>Loading...</PanelSectionRow></PanelSection>;

  const change = (patch: Patch) => {
    updateSettings(patch)
      .then((s) => { setSettings(s); setError(""); })
      .catch(() => setError("That change could not be saved."));
  };

  return (
    <>
      {error && <PanelSection><PanelSectionRow>{error}</PanelSectionRow></PanelSection>}
      <PanelSection>
        <PanelSectionRow>
          <ToggleField label="Sports and news" checked={settings.optional} onChange={(optional) => change({ optional })}
            description={settings.optional ? "Switch off to get official warnings only."
              : "Off. Your teams and news sources are kept. Official warnings are not affected."} />
        </PanelSectionRow>
        <PanelSectionRow>
          <Field focusable icon={<FaBell />} label="Only works while you are active"
            description="ToastCast pauses when Steam sees that nobody is using the device. A running game counts as active. When you are back, it shows the warnings that still apply." />
        </PanelSectionRow>
      </PanelSection>
      <WarningsSection options={options} settings={settings.warnings} change={change} reload={setSettings} />
      {settings.optional && <NewsSection options={options} settings={settings.news} change={change} />}
      {settings.optional && <SportsSection options={options} settings={settings} change={change} />}
    </>
  );
}

export default definePlugin(() => {
  const listener = addEventListener<[Alert]>("live_alert", showAlert);
  const stopWatching = watch();
  routerHook.addGlobalComponent("ToastCastBanner", Banner);
  return {
    name: "ToastCast",
    titleView: <div className={staticClasses.Title}>ToastCast</div>,
    content: <Content />,
    icon: <FaBell />,
    onDismount() {
      stopWatching();
      banners = [];
      routerHook.removeGlobalComponent("ToastCastBanner");
      removeEventListener("live_alert", listener);
    },
  };
});
