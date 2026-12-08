/* English. Keys are the English strings from app.js (t("…")); values are translations.
   To add a language: copy this file, translate `strings` and `help`, add it to index.html
   and to LANGUAGES / TEXTS in sift/i18n.py. tests/test_i18n.py checks that nothing is missing. */
(function () {
  (window.SIFT_LOCALES = window.SIFT_LOCALES || {}).en = {
    name: "English",
    code: "en-GB",
    // "1 messages" → "1 message"
    fix: (s) => s.replace(/(^|[^\d.,])1 (message|source|member|chat|digest|minute|hour|day|week)s\b/g, "$11 $2"),
    unitName: (u) => ({ min: "minutes", hour: "hours", day: "days", week: "weeks" }[u]),
    amount(n, u) {
      if (u === "min") return `${n} min`;
      const one = { hour: "hour", day: "day", week: "week" }[u];
      return n === 1 ? `1 ${one}` : `${n} ${one}s`;
    },
    every(n, u) {
      if (n === 1) return { min: "Every minute", hour: "Every hour", day: "Every day", week: "Every week" }[u];
      return `Every ${this.amount(n, u)}`;
    },
    strings: {
    },
    help: [
      { id: "what", title: "What Sift is", html: `
<p>Sift reads the Telegram channels and groups you choose, picks what matters and sends you one short message with the essentials and links to the originals — every 30 minutes, every few hours, once a day, once a week or whenever you like.</p>
<p>It signs in <b>as a regular Telegram app</b>, not as a bot. That is why it can read private channels and groups where bots are not allowed, and nobody has to add anything to their chats. It runs on your own computer; your messages and keys are not sent anywhere except the AI you choose.</p>` },
      { id: "start", title: "Getting started", html: `
<ol>
<li><b>Open Sift</b> with the shortcut on your desktop or in the apps menu. It starts in the background and opens this panel.</li>
<li><b>App keys.</b> Open <a href="https://my.telegram.org/apps" target="_blank" rel="noopener">my.telegram.org/apps</a>, sign in, create an app (any name, platform Desktop) and copy <i>api_id</i> and <i>api_hash</i> to the <a href="#/account">account page</a> — the card in the bottom-left corner.</li>
<li><b>Sign in.</b> Scan the QR code on the account page with Telegram on your phone (Settings → Devices → Link Desktop Device) — or use your phone number and the code Telegram sends. Then your cloud password, if you have one.</li>
<li><b>Create a digest</b> on the <a href="#/digests">Digests</a> page from a template, tick the chats on the Sources tab and set the schedule.</li>
<li><b>Optional: connect an AI</b> in <a href="#/settings">Settings</a> for real summaries, topics and translation. The “i” on each option explains its pros and cons.</li>
<li>Press <b>Build preview</b> to check the result, then <b>Send now</b>. After that digests arrive on schedule.</li>
</ol>` },
      { id: "schedule", title: "Schedules", html: `
<p>Each digest has its own schedule, in one of two modes:</p>
<dl>
<dt>Every…</dt><dd>Any step from 30 minutes to 8 weeks: every 30 minutes, every 3 hours, every day, every 2 weeks. Choose when the first digest comes — the rest follow at the same step. For steps under a day you can limit weekdays and set quiet hours so nothing arrives at night. Each digest contains everything since the previous one.</dd>
<dt>At exact times</dt><dd>Clock times on chosen weekdays, e.g. 08:30 and 21:00 on weekdays. You choose whether to include everything since the previous digest or a fixed period.</dd>
<dt>Extra dates</dt><dd>A one-off digest on a specific day and time, besides the schedule.</dd>
</dl>
<p>Sift must be running at delivery time. If the computer was asleep, the digest is sent as soon as it wakes up (within the catch-up window in Settings).</p>` },
      { id: "pick", title: "How the important stuff is picked", html: `
<ol>
<li>Every few minutes Sift fetches new messages from the selected chats and refreshes views and reactions. Messages are not marked as read.</li>
<li>Each message gets a score: views, reactions, replies and forwards <i>compared to what is usual for that chat</i> — so a small chat is not drowned by a huge channel — plus text length, your keywords and the chat's priority.</li>
<li>Ads, giveaways, duplicates, very short messages and your excluded words are dropped.</li>
<li>The best candidates go to the AI, which merges news about the same thing, picks the main items, groups them and writes summaries in your language and tone. Without an AI you get the top messages as they are.</li>
</ol>` },
      { id: "ai", title: "AI providers", html: `
<dl>
<dt>Anthropic Claude, OpenAI</dt><dd>Best quality. Need an API key; you pay the provider per use. A daily digest usually costs little — the price depends on the model and the number of messages.</dd>
<dt>OpenRouter</dt><dd>One key for hundreds of models, including cheap and sometimes free ones.</dd>
<dt>Ollama</dt><dd>Runs a model on your own computer. Free and fully private, but needs a fairly powerful machine.</dd>
<dt>No AI</dt><dd>Free and private: the most popular messages, first sentence as the title.</dd>
</dl>` },
      { id: "filters", title: "Topic filters and voice messages", html: `
<p><b>Topic filters</b> are set per chat: the Filters column on the Chats page, or the Filters button on a digest's Sources tab. Choose “Only these topics” (for example only cars) or “Everything except” (for example everything but ads), then pick topics from the list or type your own.</p>
<p><b>With AI</b> the decision is made by meaning: the AI understands what a message is about even when the topic is never named. Each message is checked once. <b>Without AI</b> Sift only looks for words and cannot judge meaning: posts that never name the topic are missed, and passing mentions count.</p>
<p><b>Voice messages and video notes</b> can be turned into text, chat by chat. With <b>Telegram Premium</b> Telegram does it itself, free and without limits. Without Premium Telegram gives only about two free transcriptions a week, so Sift sends recordings to the speech service from Settings (for example OpenAI), paid per minute. With neither, recordings are skipped.</p>` },
      { id: "commands", title: "Commands in Telegram", html: `
<p>Write these in your Saved Messages (or to the collector account if it runs on a separate number):</p>
<ul><li><code>/list</code> — your digests and when the next one comes</li><li><code>/now 1</code> — send digest #1 right now</li>
<li><code>/pause 1</code>, <code>/pause all</code> — pause; <code>/resume</code> — turn back on</li><li><code>/status</code> — how collecting is going</li><li><code>/panel</code> — the panel address</li></ul>` },
      { id: "always", title: "Running all the time", html: `
<ul>
<li><b>Autostart:</b> run <code>./install.sh --autostart</code> (macOS, Linux) or <code>install.bat -Autostart</code> (Windows). Sift starts with your computer and works in the background.</li>
<li><b>Stopping:</b> the power button in the bottom-left corner of the panel. Open Sift again with its shortcut.</li>
<li><b>24/7 on a server:</b> use the Dockerfile from the project (see README). Set a panel password and prefer an SSH tunnel to reach the panel.</li>
</ul>` },
      { id: "faq", title: "Questions", html: `
<dl>
<dt>Can my account get banned?</dt><dd>Telegram officially allows third-party apps through its API. Sift only reads, polls gently and waits when Telegram asks it to. For an established account the risk is low; brand-new accounts on virtual numbers are watched more closely — let them “settle” for a few days before joining many chats.</dd>
<dt>Main account or a separate one?</dt><dd>The main account already sees all your private chats; digests go to Saved Messages. A separate account (e.g. a virtual number) keeps things apart, but must join private chats again; set your main @username as the destination.</dd>
<dt>Will people see that I read their messages?</dt><dd>No. Messages are not marked read unless you enable that in Settings.</dd>
<dt>What goes to the AI?</dt><dd>Only the text of the selected candidate messages and chat names. For sensitive chats use Ollama or no AI. See <a href="#/security">Security</a>.</dd>
<dt>Where is my data?</dt><dd>In the <i>data</i> folder next to the program. The Security page shows every file.</dd>
<dt>Is it a program or a website?</dt><dd>A program on your computer. Its settings window opens in your browser at <i>localhost</i> — that address means “this computer”; nobody on the internet can open it.</dd>
<dt>Can digests stay out of Telegram?</dt><dd>Yes. On a digest's Delivery tab choose “Only in Sift”: it then appears only in History, with a number next to History when a new one arrives.</dd>
</dl>` },
    ],
  };
})();
