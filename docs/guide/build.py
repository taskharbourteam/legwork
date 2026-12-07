"""Builds guide.html and Legwork-Quickstart.pdf from the screenshots in shots/.
Run from the repo root:  .venv/bin/python docs/guide/build.py   (needs playwright + Chrome, same as capture.py)"""
import pathlib, html
from PIL import Image

HERE = pathlib.Path(__file__).parent
SM = HERE / "shots-small"; SM.mkdir(exist_ok=True)
for p in (HERE / "shots").glob("*.png"):
    im = Image.open(p).convert("RGB"); im.thumbnail((1500, 4000))
    im.save(SM / (p.stem + ".jpg"), quality=82)

CSS = """
@font-face{font-family:Inter;src:url(../../ui/fonts/InterVariable.ttf);font-weight:100 900}
@font-face{font-family:Fraunces;src:url(../../ui/fonts/Fraunces-Variable.ttf);font-weight:100 900}
:root{--bg:#FBF8F4;--glow:#FFF1E2;--line:#ECE6DD;--ink:#1E2A3A;--ink2:#475467;--ink3:#687385;--primary:#2F6BD8;--psoft:#EAF1FD;
--pink:#1D4F9F;--sun:#F4A259;--sunsoft:#FFF1E3;--green:#2E8A57;--gsoft:#E6F4EC;--amber:#A86B12;--asoft:#FDF3E1;--coral:#C2503A;--csoft:#FCEBE7}
@page{size:8.5in 11in;margin:0}
*{box-sizing:border-box}
body{margin:0;font:10.6pt/1.5 Inter,system-ui,sans-serif;color:var(--ink);-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{width:8.5in;height:11in;padding:.55in .65in .5in;background:linear-gradient(180deg,var(--glow) 0,var(--bg) 3.2in);position:relative;overflow:hidden;page-break-after:always}
.page:last-child{page-break-after:auto}
.top{display:flex;justify-content:space-between;align-items:center;font-size:8.5pt;color:var(--ink3);margin-bottom:.22in}
.brand{font-family:Fraunces,serif;font-weight:600;color:var(--ink);font-size:11pt;display:flex;align-items:center;gap:7px}
.mk{display:inline-flex;width:22px;height:22px}.mk svg{width:22px;height:22px}
.num{font-family:Fraunces,serif;font-size:10pt;color:var(--sun);font-weight:600;letter-spacing:.04em}
h1{font-family:Fraunces,serif;font-weight:600;font-size:25pt;line-height:1.15;margin:0 0 .08in}
h2{font-family:Fraunces,serif;font-weight:600;font-size:13pt;margin:.18in 0 .05in}
p{margin:.05in 0 .08in}
.lede{font-size:11.6pt;color:var(--ink2);margin-bottom:.16in;max-width:6.2in}
ol.steps{margin:.06in 0;padding:0;list-style:none;counter-reset:s}
ol.steps>li{counter-increment:s;position:relative;padding:0 0 .09in .38in}
ol.steps>li:before{content:counter(s);position:absolute;left:0;top:1px;width:22px;height:22px;border-radius:50%;background:var(--primary);color:#fff;font-weight:600;font-size:9pt;display:flex;align-items:center;justify-content:center}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:.13in .17in;margin:.1in 0}
.callout{border-radius:10px;padding:.1in .15in;margin:.1in 0;font-size:10pt}
.note{background:var(--psoft);color:var(--pink)}.warn{background:var(--asoft);color:#6b4308}.good{background:var(--gsoft);color:#1d5c3a}
.shot{border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#fff;box-shadow:0 2px 10px rgba(30,42,58,.08);margin:.1in 0}
.shot img{display:block;width:100%}
.cap{font-size:8.5pt;color:var(--ink3);margin:-.02in 0 .08in}
.ill{border:1.5px dashed var(--line);border-radius:10px;padding:.12in;background:#fff;margin:.1in 0}
.ill .tag{font-size:7.5pt;text-transform:uppercase;letter-spacing:.08em;color:var(--ink3);margin-bottom:.06in}
code,.k{font-family:ui-monospace,Menlo,monospace;font-size:9.2pt;background:#F1ECE4;padding:1px 5px;border-radius:4px}
.term{background:#1E2A3A;color:#E7EDF5;font:8.6pt/1.45 ui-monospace,Menlo,monospace;border-radius:8px;padding:.1in .14in;white-space:pre}
.btn{display:inline-block;background:var(--primary);color:#fff;border-radius:8px;padding:4px 12px;font-weight:600;font-size:9.5pt}
.btn.o{background:#fff;color:var(--ink);border:1px solid #DCD3C6}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:.18in}
.fix{background:#fff;border:1px solid var(--line);border-radius:10px;padding:.07in .14in;margin:.05in 0;font-size:10pt;line-height:1.42}
.fix>b:first-child{display:block;margin-bottom:1px}
.foot{position:absolute;left:.65in;right:.65in;bottom:.3in;font-size:8pt;color:var(--ink3);display:flex;justify-content:space-between}
table.t{width:100%;border-collapse:collapse;font-size:9.6pt}table.t td{padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}table.t td:first-child{color:var(--ink3);width:1.9in}
"""

def page(n, title, body, kicker=""):
    return f"""<section class="page"><div class="top"><div class="brand"><span class="mk"><svg viewBox="100 100 824 824" aria-hidden="true"><defs><linearGradient id="lw-g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF1E2"/><stop offset="1" stop-color="#FDDDB8"/></linearGradient></defs><rect x="100" y="100" width="824" height="824" rx="186" fill="url(#lw-g)"/> <g transform="translate(-6 8)"> <path d="M470 616 a102 102 0 0 1 204 0 z" fill="#F29A52"/> <g stroke="#F4A259" stroke-width="34" stroke-linecap="round"> <line x1="572" y1="440" x2="572" y2="486"/> <line x1="466" y1="484" x2="498" y2="516"/> <line x1="678" y1="484" x2="646" y2="516"/> </g> <path d="M360 252 V664 H690" fill="none" stroke="#2F6BD8" stroke-width="108" stroke-linecap="round" stroke-linejoin="round"/> <line x1="360" y1="780" x2="690" y2="780" stroke="#A9C3F2" stroke-width="30" stroke-linecap="round"/> </g></svg></span>Legwork</div><div>Quickstart · page {n} of 10</div></div>
{('<div class="num">'+kicker+'</div>') if kicker else ''}<h1>{title}</h1>{body}
<div class="foot"><span>Early version, v0.1 · Mac only · everything runs on your computer</span><span>github.com/taskharbourteam/legwork</span></div></section>"""

def shot(name, cap="", crop=None):
    st = f' style="max-height:{crop}in;overflow:hidden"' if crop else ''
    s = f'<div class="shot"{st}><img src="shots-small/{name}.jpg"></div>'
    return s + (f'<div class="cap">{cap}</div>' if cap else '')

P = []
P.append(page(1, "Your résumé helper that<br>never leaves your Mac", f"""
<p class="lede">Legwork turns your real work history into résumés and cover letters for each job. It only writes what you have confirmed is true, and the AI that does the writing runs on your own computer.</p>
{shot("home",crop=2.9,cap="What Legwork looks like when it is running. This and every picture in this guide uses a made-up person.")}
<h2>Before you start</h2>
<table class="t">
<tr><td>A Mac</td><td>Version 1 works on Mac only. Windows is not supported yet.</td></tr>
<tr><td>Memory</td><td>8 GB is the minimum. 16 GB or more gives better results. The installer picks an AI model that fits your Mac.</td></tr>
<tr><td>Free disk space</td><td>About 6 to 15 GB, mostly for the AI model download.</td></tr>
<tr><td>Internet</td><td>Needed once, to download the installer tools and the model. After that, writing drafts does not use the internet.</td></tr>
<tr><td>Time</td><td>About 20 to 40 minutes the first time, mostly waiting for the download.</td></tr>
<tr><td>Chrome</td><td>Only for the optional job finder (page 7).</td></tr>
</table>
<div class="callout note">You do not need to know how to code. If you get stuck at any point, page 9 covers the most common problems.</div>
""", "START HERE"))

P.append(page(2, "Download Legwork and<br>open the installer", f"""
<ol class="steps">
<li><b>Go to the Legwork page on GitHub</b> (<code>github.com/taskharbourteam/legwork</code>) and download the project as a zip file. Look for the green <span class="btn" style="background:var(--green)">Code</span> button, then <b>Download ZIP</b>.</li>
<li><b>Unzip it</b> by double-clicking the file in your Downloads folder, then <b>drag the folder somewhere you will keep it</b>, such as your Documents folder. Legwork runs from that folder, so if you move it later, run the installer again.</li>
<li><b>Right-click</b> <code>Install Legwork.command</code> and choose <b>Open</b>. Do not double-click it the first time.</li>
<li>macOS shows a warning because the file is not signed by Apple. Click <b>Open</b> again to continue.</li>
</ol>
<div class="ill"><div class="tag">Illustration · your screen will look a little different depending on your macOS version</div>
<div class="cols"><div>
<div style="font-weight:600;margin-bottom:4px">Step 1 · GitHub</div>
<div style="border:1px solid #d0d7de;border-radius:8px;padding:10px;background:#f6f8fa"><span class="btn" style="background:#2da44e">&lt;&gt; Code ▾</span>
<div style="margin-top:8px;font-size:9pt;border:1px solid #d0d7de;background:#fff;border-radius:6px;padding:6px 8px">Clone · Open with GitHub Desktop<br><b>Download ZIP</b></div></div></div>
<div><div style="font-weight:600;margin-bottom:4px">Step 3 · Finder</div>
<div style="border:1px solid #d0d7de;border-radius:8px;padding:10px;background:#f6f8fa;font-size:9pt">Install Legwork.command<br><span style="color:#687385">right-click →</span> <b>Open</b></div>
<div style="font-weight:600;margin:8px 0 4px">Step 4 · macOS warning</div>
<div style="border:1px solid #d0d7de;border-radius:8px;padding:8px 10px;background:#fff;font-size:9pt">macOS cannot verify the developer. <span class="btn o" style="padding:1px 8px">Cancel</span> <span class="btn" style="padding:1px 8px">Open</span></div></div></div></div>
<div class="callout warn"><b>Why the warning?</b> Legwork is a free project that is not registered with Apple, so macOS cannot check who made it. The installer is a plain text file you can open and read. It does not need your administrator password. If macOS does not offer an Open button, open <b>System Settings → Privacy &amp; Security</b>, scroll down, and choose <b>Open Anyway</b> next to the installer.</div>
""", "STEP 1"))

P.append(page(3, "What the installer does", f"""
<p class="lede">A Terminal window opens and explains each step before it does it. You can stop at any time by closing the window, and you can run it again if something goes wrong.</p>
<ol class="steps">
<li><b>Checks your Mac.</b> Memory, free disk space, and which AI model fits. It stops with a plain message if your Mac is too small.</li>
<li><b>Installs <code>uv</code></b> if you do not have it. This is the small tool that runs Legwork. It comes from astral.sh.</li>
<li><b>Looks for Ollama.</b> Ollama is the program that runs the AI on your Mac. If it is missing, the installer opens its download page and waits. Download it, drag it to Applications, and open it once.</li>
<li><b>Downloads the AI model.</b> This is the slow part, several gigabytes. Progress is shown in the window.</li>
<li><b>Installs Legwork's parts</b> into a hidden folder inside the Legwork folder.</li>
<li><b>Adds a Legwork icon</b> to Applications and opens the app.</li>
</ol>
<div class="ill"><div class="tag">Illustration · the installer's opening message (model and sizes depend on your Mac)</div>
<div class="term">Legwork installer
macOS 15.x, arm64, 16 GB memory, 120 GB free disk space.
Model that fits this Mac: gpt-oss:20b (download roughly 14 GB).

Here is what happens next:
  - install uv (if missing) from astral.sh
  - check for Ollama, and open its download page if it is missing
  - download the model through Ollama (the slow part)
  - install Legwork's packages
  - add a Legwork icon to Applications and open the app
Your career data is never touched by the installer.</div></div>
<table class="t">
<tr><td>Model chosen by memory</td><td>16 GB or more: gpt-oss:20b · 12 GB: gemma3:12b · 8 GB: llama3.1:8b</td></tr>
<tr><td>Administrator password</td><td>Never asked for.</td></tr>
<tr><td>Installer log</td><td><code>~/Legwork/install.log</code> in your home folder. Send this if you ask for help.</td></tr>
</table>
<div class="callout note">This installer has so far been tried only in a test setup, not on many real Macs. If it stops, it tells you why. Please tell us what happened (page 9).</div>
""", "STEP 2"))

P.append(page(4, "Open Legwork and check<br>your computer", f"""
<p class="lede">Open <b>Legwork</b> from your Applications folder. After a few seconds it opens in your web browser. The address is <code>http://127.0.0.1:8787</code>, which means “this computer”, so nobody else can see it.</p>
<ol class="steps"><li>Click <b>Settings</b> in the left menu.</li>
<li>Read the <b>This computer</b> card at the top. It tells you your memory, which models are installed, and whether Legwork's AI is ready. A <b>Local AI ready</b> dot also shows at the bottom left on every page.</li>
<li>If a yellow warning says the model is a lot for your memory, close big apps like Chrome while you use Legwork, or pick a smaller model from the <b>Recommended</b> list.</li></ol>
{shot("settings",crop=4.4,cap="The Settings page. Memory, models and the Local AI ready light are all in one place.")}
<div class="callout note">If the dot is not green, Ollama is probably not open. Open the Ollama app, then click <b>Check again</b>.</div>
""", "STEP 3"))

P.append(page(5, "Add your work history<br>and confirm it", f"""
<p class="lede">Everything Legwork writes comes from your <b>evidence file</b>: the jobs, results, skills and schooling you have confirmed. This is the most important step, and it is worth a few minutes.</p>
<ol class="steps"><li>Click <b>Evidence</b>. Drop in your current résumé, a LinkedIn PDF, or rough career notes. Word, PDF, Markdown and plain text all work. You can also paste text.</li>
<li>Click <b>Build my evidence file</b>. The AI on your Mac reads it and turns it into short lines. This takes a few minutes. Nothing is uploaded.</li>
<li>Go through each tab: Profile, Experience, Education &amp; awards, Skills, Never claim, and Preferences.</li>
<li><b>Confirm a line only when you could back it up in an interview.</b> Fix or delete anything wrong. Legwork will not use lines you have not confirmed.</li></ol>
<div class="cols"><div>{shot("evidence-empty","Start here: drop a file or paste text.",2.0)}</div><div>{shot("evidence-confirmed","After you confirm, the lines are ready to use.",2.0)}</div></div>
<div class="callout good"><b>Use “Never claim”.</b> Add anything you do not want written about you, such as a degree you did not finish or a tool you have only touched once. Legwork checks drafts against this list.</div>
<div class="callout note">Under <b>Preferences</b> you can set a salary floor and the kinds of jobs you want. Legwork uses these when it tells you whether a job is worth applying for.</div>
""", "STEP 4"))

P.append(page(6, "Your first application", f"""
<ol class="steps"><li>Click <b>New application</b> and paste the full job posting.</li>
<li><b>Read your fit.</b> Legwork matches each must-have in the posting against your confirmed evidence and tells you plainly how strong a match it is. The grade is worked out by the program from those matches, not by the AI's opinion. Gaps are shown only to you, and never appear in your documents.</li>
<li>If you choose to go ahead, click to write drafts. This takes a few minutes while your Mac works.</li>
<li><b>Review your drafts.</b> You get a one-page résumé and a cover letter. Edit anything. Download PDF or Word versions.</li></ol>
{shot("drafts-top","The fit check, shown with a made-up person and posting.",4.6)}
<div class="callout warn"><b>Always read every draft before you send it.</b> The pre-send checks catch most invented numbers, banned phrases and missing details, and they tell you what they changed, but they cannot catch everything. Legwork never submits anything for you. You press Submit on the employer's site yourself.</div>
<p style="font-size:9.6pt;color:var(--ink2)">Legwork writes plain, single-column files. It cannot promise that any particular hiring system will rank you higher.</p>
""", "STEP 5"))

P.append(page(7, "Optional: the Chrome job finder", f"""
<p class="lede">The job finder watches job-board searches you save and fit-checks new postings for you, so you only look at jobs that are worth your time. It is off until you set it up.</p>
<ol class="steps"><li>In Legwork, open <b>Settings</b> and find the job finder card. Add a saved search from a supported board, such as Job Bank.</li>
<li>In Chrome, type <code>chrome://extensions</code> in the address bar and press Return. Turn on <b>Developer mode</b> (top right).</li>
<li>Click <b>Load unpacked</b> and choose the <code>extension</code> folder inside your Legwork folder. Settings shows its exact location.</li>
<li>Optional: pin “Legwork job finder” from Chrome's puzzle-piece menu. Settings will then say the job finder is <b>connected</b>.</li></ol>
<div class="ill"><div class="tag">Illustration · Chrome's extensions page (Chrome may move things around between versions)</div>
<div style="display:flex;justify-content:space-between;align-items:center;border:1px solid #d0d7de;border-radius:8px;padding:8px 12px;background:#f6f8fa;font-size:9.5pt">
<b>Extensions</b><span>Developer mode ⬤━</span></div>
<div style="margin-top:6px;display:flex;gap:8px;font-size:9.5pt"><span class="btn o">Load unpacked</span><span class="btn o">Pack extension</span><span class="btn o">Update</span></div></div>
<div class="callout warn"><b>What to know before you turn this on</b><br>
• Chrome will list many job sites when you load it. It needs that permission to read those pages. It hands what it finds only to Legwork on your computer.<br>
• The page visits go to the job sites themselves, signed in as you.<br>
• <b>LinkedIn's terms forbid bots and browser add-ons that copy its pages.</b> Automated reading of LinkedIn may break those terms, and LinkedIn could limit your account. It is separate and off by default. Read LinkedIn's terms and decide for yourself.</div>
<div class="callout note">The finder only works while Chrome is open on your Mac.</div>
""", "OPTIONAL"))

P.append(page(8, "Optional: see replies from<br>your Gmail", f"""
<p class="lede">Legwork can watch your inbox for replies to your applications (receipts, interview requests, rejections, offers) and suggest tracker updates for you to accept. It is off until you connect it.</p>
<div class="cols"><div>
<h2 style="margin-top:0">What it does</h2>
<p>It only <b>reads</b>. It opens your mailbox in read-only mode and never sends, deletes or moves email.</p>
<p>It keeps only the sender, subject, date and a short preview (up to 280 characters) of each message it keeps.</p>
<p>Your app password is kept in the macOS Keychain, or in a file only your user account can open if the Keychain is not available.</p></div>
<div><h2 style="margin-top:0">What it needs</h2>
<p>A Gmail app password. This is a 16-letter code Google makes for one app. Google only offers app passwords if <b>2-Step Verification</b> is turned on for your account.</p>
<p>It may not be offered for work or school accounts, or for accounts protected only by security keys or Advanced Protection.</p></div></div>
<h2>Connect it</h2>
<ol class="steps"><li>Make sure 2-Step Verification is on in your Google Account's Security settings.</li>
<li>In Legwork, open <b>Settings → Gmail</b> and click the link to open Google's <b>App passwords</b> page (<code>myaccount.google.com/apppasswords</code>). Create one and name it “Legwork”.</li>
<li>Copy the 16 letters Google shows you. Paste them into Legwork along with your Gmail address, then click <b>Connect Gmail</b>.</li></ol>
<div class="callout warn"><b>If you change your Google password,</b> Google cancels your app passwords. Make a new one and paste it in again. You can also remove Legwork's access at any time from the same App passwords page.</div>
<div class="callout note">Google recommends “Sign in with Google” over app passwords where an app supports it. Legwork does not, so it uses an app password. If you would rather not, skip this page. Everything else works without Gmail.</div>
""", "OPTIONAL"))

P.append(page(9, "When something goes wrong", f"""
<div class="fix"><b>The installer says my Mac is too small, or the disk is too full.</b>Legwork needs at least 8 GB of memory and several GB free. Free up space and run the installer again.</div>
<div class="fix"><b>The Settings page says Ollama isn't running.</b>Open the Ollama app from Applications, wait a few seconds, then click <b>Check again</b>. The Legwork icon also tries to wake it for you.</div>
<div class="fix"><b>Fit checks or drafts are very slow, or stall.</b>Your model may be too big for your memory. Close Chrome and other big apps, or install a smaller model. Settings lists recommended ones with a Copy button for the command to paste into Terminal.</div>
<div class="fix"><b>An application shows an error with “Try again”.</b>Click <b>Try again</b>. If it keeps happening, check that Ollama is running and that the posting you pasted is the whole text.</div>
<div class="fix"><b>The import says it lost touch with Legwork.</b>Make sure the Legwork icon is still running. Open it again and retry the import.</div>
<div class="fix"><b>Gmail says it couldn't reach Gmail.</b>Check your internet connection. If it still fails, make a new app password (page 8).</div>
<div class="fix"><b>The job finder says it isn't connected.</b>Chrome must be open and the extension loaded from the <code>extension</code> folder (page 7).</div>
<h2>Where to look, and what to send</h2>
<table class="t">
<tr><td>Installer log</td><td><code>~/Legwork/install.log</code></td></tr>
<tr><td>App log</td><td><code>~/Legwork/data/server.log</code></td></tr>
</table>
<p style="font-size:9.6pt;color:var(--ink2)">These logs are ordinary text files. Before you send one to anyone, open it and check it. They can include the names of files and job titles from your own use. Legwork does not write your Gmail app password to them.</p>
<div class="callout note">To report a problem, open an issue on the project's GitHub page and say what you clicked and what you saw. Please do not paste your résumé or evidence file into a public issue.</div>
""", "HELP"))

P.append(page(10, "Back up, update and remove", f"""
<h2 style="margin-top:0">Where your data lives</h2>
<table class="t">
<tr><td>Your evidence file</td><td><code>~/Legwork/data/evidence.json</code> (with a backup, <code>evidence.bak.json</code>)</td></tr>
<tr><td>Applications and files</td><td><code>~/Legwork/data/applications/</code></td></tr>
<tr><td>Settings and history</td><td><code>~/Legwork/data/legwork.db</code></td></tr>
</table>
<p>This data folder is separate from the app folder, so updating or deleting the app does not touch it.</p>
<h2>Back up</h2>
<p>Your evidence file is the one thing that is hard to recreate. Copy <code>evidence.json</code> to a safe place now and then, such as a USB drive or a private cloud folder. Legwork's Evidence page also has an <b>Export</b> button.</p>
<h2>Update</h2>
<p>Download the new version from GitHub, unzip it next to the old one, and run <code>Install Legwork.command</code> from the new folder (right-click, Open). Your data is untouched. When the new version works, you can delete the old app folder.</p>
<h2>Remove</h2>
<ol class="steps"><li>Quit Legwork, then drag <b>Legwork</b> out of Applications into the Trash.</li>
<li>Delete the Legwork app folder you unzipped.</li>
<li>Delete <code>~/Legwork</code> <b>only if you also want to erase your evidence and all your drafts.</b> This cannot be undone.</li>
<li>Remove the Chrome extension from <code>chrome://extensions</code>, and revoke the Gmail app password on Google's App passwords page, if you used them.</li>
<li>Ollama and its models are separate. To free the space, quit Ollama and delete it from Applications. The downloaded models live in <code>~/.ollama</code>.</li></ol>
<div class="callout good"><b>Your privacy in one paragraph.</b> Your evidence, drafts and files stay on your Mac. Legwork listens only on your own computer and rejects requests from other websites. Nothing leaves it unless you switch on the optional Gmail check (which talks to Google) or the Chrome job finder (which visits job sites), or you point the Ollama address in Settings at another machine. Downloading Ollama and its models uses the internet outside Legwork. The full wording is in <code>PRIVACY.md</code>.</div>
""", "KEEPING IT TIDY"))

doc = f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Legwork Quickstart</title><style>{CSS}</style></head><body>{''.join(P)}</body></html>"
(HERE / "guide.html").write_text(doc)

from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(); pg.goto(f"file://{HERE/'guide.html'}"); pg.wait_for_timeout(800)
    pg.pdf(path=str(HERE / "Legwork-Quickstart.pdf"), width="8.5in", height="11in", print_background=True)
    b.close()
print("built")
