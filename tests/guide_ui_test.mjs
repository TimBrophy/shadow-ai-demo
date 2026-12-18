// Browser test of the presenter console: renders every view in headless Chrome and asserts it loaded, shows no undefined or [object ...], and has the expected structure.
// Dev-only (needs Node and Google Chrome on the host; not shipped in the export). Start the console first, for example:
//   SHADOW_AI_HOME=$PWD/local GUIDE_BIND=127.0.0.1 GUIDE_PORT=3299 python3 scripts/guide_server.py &   then   node tests/guide_ui_test.mjs
import { execFileSync } from "node:child_process";
const CH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
// The console opens on Present. Prepare and Backup (with its six pages) hold the rest; the old #/data style addresses still work.
const views = {"": {screen: true, layer: true}, "#/run/open": {thesis: true, layer: true}, "#/run/cost": {screen: true, why: true, doCard: true, deliv: true}, "#/run/risk": {why: true, doCard: true}, "#/run/assistant": {why: true, doCard: true}, "#/run/join": {why: true, doCard: true, advisor: true, deliv: true, allEvidence: true}, "#/run/close": {thesis: true}, "#/prep": {}, "#/backup/data": {cards: 12}, "#/backup/demo": {advisor: true}, "#/data": {cards: 12}, "#/pipeline": {kv: 10}, "#/assets": {assets: true}, "#/prompts": {}, "#/limits": {}};
let bad = 0;
for (const [v, want] of Object.entries(views)) {
  const dom = execFileSync(CH, ["--headless=new","--disable-gpu","--no-sandbox","--virtual-time-budget=4000","--dump-dom",(process.env.GUIDE_URL || "http://127.0.0.1:3299/")+v], {encoding:"utf8", stdio:["ignore","pipe","ignore"]});
  const m = dom.match(/<main[^>]*>([\s\S]*)<\/main>/);
  const html = m ? m[1] : "";
  const text = html.replace(/<[^>]+>/g," ").replace(/\s+/g," ");
  const cards = (html.match(/class="src"/g) || []).length, kv = (html.match(/<dt>/g) || []).length;
  const checks = {loaded: text.length > 200 && !/Loading the story|could not load/.test(text), clean: !/undefined|\[object|NaN|https?:\/\/127/.test(text)};
  if (v === "") checks.threeTabs = /Present/.test(dom) && /Prepare/.test(dom) && /Backup/.test(dom) && !/>Slides</.test(dom);
  if (want.screen) checks.screen = /Next: /.test(text) && /Notes \(N\)/.test(text);
  if (want.doCard) checks.doCard = /Open in Kibana/.test(text) && /Point at/.test(text);
  if (want.advisor) checks.advisor = /Ask the advisor/i.test(text) && /K6|unapproved model/.test(text);
  if (want.thesis) checks.thesis = /Elastic holds all three/.test(text);
  if (want.layer) checks.layer = /Security traces/.test(text) && /Operations traces/.test(text) && /company's own records/.test(text);
  if (want.why) checks.why = /Why Elastic/i.test(text);
  if (want.deliv) checks.deliv = /How it is delivered/.test(text) && /Configuration/.test(text) && /Evidence used/.test(text);
  if (want.allEvidence) checks.allEvidence = (html.match(/class="ev [a-z]+ on"/g) || []).length === 3;
  if (want.cards) checks.cards = cards === want.cards;
  if (want.assets) checks.assets = /Deployed assets/.test(text) && /Workflows/.test(text) && /AI Overview/.test(text) && /AI Risk Advisor/.test(text);
  if (want.kv) checks.kv = kv >= want.kv;
  const ok = Object.values(checks).every(Boolean); if (!ok) bad++;
  console.log((ok ? "OK  " : "BAD ") + v.padEnd(20), text.length, JSON.stringify(checks), cards ? "cards "+cards : "", kv ? "kv "+kv : "");
}
process.exit(bad ? 1 : 0);
