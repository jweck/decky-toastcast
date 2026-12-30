import {
  ButtonItem, DropdownItem, Field, Navigation, PanelSection, PanelSectionRow,
  SliderField, ToggleField, staticClasses,
} from "@decky/ui";
import { addEventListener, callable, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { FaExclamationTriangle, FaFutbol, FaNewspaper } from "react-icons/fa";

interface Option { id: string; name: string }
interface Team extends Option { league: string }
interface Settings {
  teams: Team[];
  cups: boolean;
  lead_minutes: number;
  alerts: Record<string, boolean>;
  news: { enabled: boolean; region: string; interval: number };
  warnings: { enabled: boolean; district: string; level: string; language: string };
}
interface Options {
  leagues: Option[]; regions: Option[]; states: Option[]; districts: Option[]; levels: Option[]; languages: Option[];
}
interface Warnings {
  checked: number | null; failed: boolean; warnings: { id: string; title: string; detail: string }[];
}
type Patch = Partial<Omit<Settings, "news" | "alerts" | "warnings">> & {
  alerts?: Record<string, boolean>;
  news?: Partial<Settings["news"]>;
  warnings?: Partial<Settings["warnings"]>;
};
interface Match { id: string; state: "pre" | "in" | "post"; start: number; clock: string; text: string }
interface Alert { kind: string; title: string; body: string; link?: string }

const getOptions = callable<[], Options>("get_options");
const getSettings = callable<[], Settings>("get_settings");
const updateSettings = callable<[Patch], Settings>("update_settings");
const getTeams = callable<[string], Option[]>("get_teams");
const getMatches = callable<[], { matches: Match[]; error: string }>("get_matches");

const getWarnings = callable<[], Warnings>("get_warnings");

const setToastsOn = callable<[boolean], void>("set_toasts_on");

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

// Tells the backend to stop or go on, and says so once each time toasts get switched off.
function watchToasts() {
  let reported: boolean | undefined;
  let announced = false;
  const check = () => {
    const on = toastsOn();
    if (on) announced = false;
    else if (!announced) {
      announced = true;
      // Steam still shows critical toasts, so this one gets through.
      toaster.toast({
        title: "ToastCast has stopped", body: TOASTS_OFF, icon: <FaExclamationTriangle />,
        duration: 15000, critical: true, onClick: openNotificationSettings,
      });
    }
    if (on !== reported) setToastsOn(on).then(() => { reported = on; }).catch(() => {});
  };
  check();
  const timer = setInterval(check, 3000);
  return () => clearInterval(timer);
}

const ALERTS: [string, string][] = [
  ["reminder", "Match starting soon"], ["kickoff", "Kick-off"], ["goal", "Goals"],
  ["yellow", "Yellow cards"], ["red", "Red cards"], ["halftime", "Half time"], ["fulltime", "Full time"],
];

const toOptions = (items: Option[]) => items.map((i) => ({ data: i.id, label: i.name }));

const when = (m: Match) =>
  m.state === "in" ? `LIVE ${m.clock}` : m.state === "post" ? "Finished"
    : new Date(m.start * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });

function showAlert(alert: Alert) {
  const warning = alert.kind === "warning";
  const link = alert.link;
  toaster.toast({
    title: alert.title,
    body: alert.body,
    icon: warning ? <FaExclamationTriangle /> : alert.kind === "news" ? <FaNewspaper /> : <FaFutbol />,
    duration: warning ? 15000 : 8000,
    critical: warning,
    onClick: link ? () => Navigation.NavigateToExternalWeb(link) : undefined,
  });
}

function WarningsSection({ options, settings, change }: {
  options: Options; settings: Settings["warnings"]; change: (patch: Patch) => void;
}) {
  const [state, setState] = useState(settings.district.slice(0, 2) || "11");
  const [status, setStatus] = useState<Warnings>();
  const active = settings.enabled && !!settings.district;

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
  }, [active, settings.district, settings.language]);

  const set = (warnings: Patch["warnings"]) => change({ warnings });
  const checked = status?.checked
    ? `Last checked ${new Date(status.checked * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "";

  return (
    <PanelSection title="Official warnings (Germany)">
      <PanelSectionRow>
        <ToggleField label="Warning alerts" checked={settings.enabled} onChange={(enabled) => set({ enabled })}
          description="An extra only. Do not rely on it: nothing arrives while the device is asleep or offline." />
      </PanelSectionRow>
      {settings.enabled && (
        <>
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
          <PanelSectionRow>
            <DropdownItem label="State" rgOptions={toOptions(options.states)} selectedOption={state}
              onChange={(o) => setState(o.data)} />
          </PanelSectionRow>
          <PanelSectionRow>
            <DropdownItem label="District" strDefaultLabel="Choose a district"
              rgOptions={toOptions(options.districts.filter((d) => d.id.startsWith(state)))}
              selectedOption={settings.district.startsWith(state) ? settings.district : null}
              onChange={(o) => set({ district: o.data })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <DropdownItem label="Alert me for" rgOptions={toOptions(options.levels)} selectedOption={settings.level}
              onChange={(o) => set({ level: o.data })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <DropdownItem label="Language" description="German is used when there is no translation"
              rgOptions={toOptions(options.languages)} selectedOption={settings.language}
              onChange={(o) => set({ language: o.data })} />
          </PanelSectionRow>
        </>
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

function Main() {
  const [options, setOptions] = useState<Options>();
  const [settings, setSettings] = useState<Settings>();
  const [league, setLeague] = useState("eng.1");
  const [teams, setTeams] = useState<Option[]>([]);
  const [teamError, setTeamError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [live, setLive] = useState<{ matches: Match[]; error: string }>({ matches: [], error: "" });
  const [error, setError] = useState("");
  const sliderTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    Promise.all([getOptions(), getSettings()])
      .then(([o, s]) => { setOptions(o); setSettings(s); })
      .catch(() => setError("ToastCast could not load. Try restarting Decky."));
    const refresh = () => { getMatches().then(setLive).catch(() => {}); };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let current = true;
    setTeams([]);
    setTeamError(false);
    getTeams(league)
      .then((t) => { if (current) setTeams(t); })
      .catch(() => { if (current) setTeamError(true); });
    return () => { current = false; };
  }, [league, attempt]);

  if (error && !settings) return <PanelSection><PanelSectionRow>{error}</PanelSectionRow></PanelSection>;
  if (!options || !settings) return <PanelSection><PanelSectionRow>Loading...</PanelSectionRow></PanelSection>;

  const change = (patch: Patch) => {
    updateSettings(patch)
      .then((s) => { setSettings(s); setError(""); })
      .catch(() => setError("That change could not be saved."));
  };
  const changeLead = (lead_minutes: number) => {
    setSettings({ ...settings, lead_minutes });
    clearTimeout(sliderTimer.current);
    sliderTimer.current = setTimeout(() => change({ lead_minutes }), 400);
  };
  const follow = (id: string) => {
    const team = teams.find((t) => t.id === id);
    if (team) change({ teams: [...settings.teams.filter((t) => t.id !== id), { ...team, league }] });
  };

  return (
    <>
      <PanelSection title="Matches">
        {(error || live.error) && <PanelSectionRow>{error || live.error}</PanelSectionRow>}
        {live.matches.map((m) => (
          <PanelSectionRow key={m.id}><Field focusable label={m.text} description={when(m)} /></PanelSectionRow>
        ))}
        {!live.matches.length && !live.error && (
          <PanelSectionRow>
            {settings.teams.length ? "No matches in the next 7 days." : "Follow a team to get started."}
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="My teams">
        {settings.teams.map((t) => (
          <PanelSectionRow key={t.id}>
            <ButtonItem layout="below" label={t.name}
              onClick={() => change({ teams: settings.teams.filter((x) => x.id !== t.id) })}>
              Unfollow
            </ButtonItem>
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <DropdownItem label="League" rgOptions={toOptions(options.leagues)} selectedOption={league}
            onChange={(o) => setLeague(o.data)} />
        </PanelSectionRow>
        <PanelSectionRow>
          {teamError ? (
            <ButtonItem layout="below" label="Teams could not load" onClick={() => setAttempt(attempt + 1)}>
              Try again
            </ButtonItem>
          ) : (
            <DropdownItem label="Follow a team" rgOptions={toOptions(teams)} selectedOption={null}
              strDefaultLabel={teams.length ? "Choose a team" : "Loading..."} disabled={!teams.length}
              onChange={(o) => follow(o.data)} />
          )}
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField label="Include cups" description="Domestic cups and continental competitions"
            checked={settings.cups} onChange={(cups) => change({ cups })} />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Match alerts">
        {ALERTS.map(([key, label]) => (
          <PanelSectionRow key={key}>
            <ToggleField label={label} checked={settings.alerts[key]}
              onChange={(on) => change({ alerts: { [key]: on } })} />
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <SliderField label="Remind me before (minutes)" value={settings.lead_minutes}
            min={5} max={60} step={5} showValue onChange={changeLead} />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => showAlert({
            kind: "goal", title: "⚽ GOAL! Test United", body: "Test United 1-0 Sample City · 23' A. Player",
          })}>Send a test alert</ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <WarningsSection options={options} settings={settings.warnings} change={change} />

      <PanelSection title="News">
        <PanelSectionRow>
          <ToggleField label="News alerts" description="New BBC News headlines"
            checked={settings.news.enabled} onChange={(enabled) => change({ news: { enabled } })} />
        </PanelSectionRow>
        {settings.news.enabled && (
          <>
            <PanelSectionRow>
              <DropdownItem label="Region" rgOptions={toOptions(options.regions)}
                selectedOption={settings.news.region} onChange={(o) => change({ news: { region: o.data } })} />
            </PanelSectionRow>
            <PanelSectionRow>
              <DropdownItem label="Check every"
                rgOptions={[5, 15, 30, 60].map((n) => ({ data: n, label: `${n} minutes` }))}
                selectedOption={settings.news.interval}
                onChange={(o) => change({ news: { interval: o.data } })} />
            </PanelSectionRow>
          </>
        )}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  const listener = addEventListener<[Alert]>("live_alert", showAlert);
  const stopWatching = watchToasts();
  return {
    name: "ToastCast",
    titleView: <div className={staticClasses.Title}>ToastCast</div>,
    content: <Content />,
    icon: <FaFutbol />,
    onDismount() {
      stopWatching();
      removeEventListener("live_alert", listener);
    },
  };
});
