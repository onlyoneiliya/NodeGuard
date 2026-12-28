/* NodeGuard panel — vanilla JS SPA (no external dependencies, no CDN). */
'use strict';

(() => {
  // ------------------------------------------------------------------ //
  // Constants & tiny helpers
  // ------------------------------------------------------------------ //

  // Secret URL prefix injected by the server ("" for a root-mounted panel).
  const BASE = String(document.documentElement.getAttribute('data-base') || '').replace(/\/+$/, '');

  const POLL_MS = 4000;
  const GIB = 1024 ** 3;
  const TIB = 1024 ** 4;
  const MIB = 1024 ** 2;

  // ------------------------------------------------------------------ //
  // Bilingual UI (Persian RTL by default + English LTR)
  // ------------------------------------------------------------------ //
  // Persian UI strings are the translation keys; EN maps them to English.
  // No extra library, font or network request is needed (system UI font for EN).

  /* i18n:raw-start */
  const LANG_NAMES = { fa: 'فارسی', en: 'English' };
  const MSG = {
    sessionExpired: 'نشست شما منقضی شده است؛ لطفاً دوباره وارد شوید.',
    connectFailed: 'ارتباط با پنل برقرار نشد؛ اتصال شبکه یا سرویس پنل را بررسی کنید.',
  };
  /* i18n:raw-end */

  function readStoredLang() {
    try {
      const v = window.localStorage.getItem('nodeguard.lang');
      return v === 'en' ? 'en' : 'fa';
    } catch (err) { return 'fa'; }
  }

  let LANG = readStoredLang();
  const EN = {
    "فارسی": "Persian",
    "نشست شما منقضی شده است؛ لطفاً دوباره وارد شوید.": "Your session has expired; please sign in again.",
    "ارتباط با پنل برقرار نشد؛ اتصال شبکه یا سرویس پنل را بررسی کنید.": "Could not connect to the panel; check the network connection or the panel service.",
    "تغییر زبان": "Change language",
    "هرگز": "Never",
    "چند لحظه پیش": "Just now",
    "{0} ثانیه پیش": "{0}s ago",
    "{0} دقیقه پیش": "{0}m ago",
    "{0} ساعت پیش": "{0}h ago",
    "{0} روز پیش": "{0}d ago",
    "{0} روز و {1} ساعت": "{0}d {1}h",
    "{0} ساعت و {1} دقیقه": "{0}h {1}m",
    "{0} دقیقه": "{0}m",
    "{0} ثانیه": "{0}s",
    "منقضی شده ({0} پیش)": "Expired ({0} ago)",
    "منقضی شده": "Expired",
    "{0} ساعت": "{0}h",
    "{0} روز": "{0}d",
    "{0} روز {1} ساعت": "{0}d {1}h",
    "{0} ساعت {1} دقیقه": "{0}h {1}m",
    "آنلاین": "Online",
    "آفلاین": "Offline",
    "در انتظار اتصال": "Waiting for connection",
    "نامشخص": "Unknown",
    "پیدا نشد": "Not found",
    "متوقف (محدودیت)": "Stopped (limit)",
    "در حال اجرا": "Running",
    "متوقف": "Stopped",
    "خطا": "Error",
    "در حال راه‌اندازی": "Starting",
    "در حال توقف": "Stopping",
    "در حال ری‌استارت": "Restarting",
    "سقف ترافیک": "Traffic cap",
    "محدودیت زمانی": "Time limit",
    "محدودیت": "Limit",
    "سقف ترافیک مجاز این نود پر شده و به‌صورت خودکار متوقف شده است. برای روشن شدن، سقف را افزایش دهید یا ترافیک را ریست کنید.": "This node has reached its traffic cap and was stopped automatically. To turn it on again, raise the cap or reset the traffic.",
    "زمان مجاز این نود به پایان رسیده و به‌صورت خودکار متوقف شده است. برای روشن شدن، تاریخ انقضا را تمدید کنید یا محدودیت زمانی را بردارید.": "The time limit for this node has ended and it was stopped automatically. To turn it on again, extend the expiry date or remove the time limit.",
    "این نود به‌دلیل {0} به‌صورت خودکار متوقف شده است.": "This node was stopped automatically because of {0}.",
    "ورود موفق": "Successful sign-in",
    "تلاش ناموفق ورود": "Failed sign-in attempt",
    "خروج از حساب": "Signed out",
    "تغییر رمز عبور": "Password changed",
    "راه‌اندازی اولیه پنل": "Panel initial setup",
    "افزودن سرور": "Server added",
    "ویرایش سرور": "Server edited",
    "حذف سرور": "Server deleted",
    "اتصال ایجنت به سرور": "Agent connected to server",
    "ساخت توکن نصب جدید": "New install token created",
    "تغییر محدودیت نود": "Node limits changed",
    "ریست ترافیک نود": "Node traffic reset",
    "تغییر تنظیمات پنل": "Panel settings changed",
    "اجرای دستور شل": "Shell command executed",
    "اسکن مجدد نودها": "Nodes re-discovered",
    "به‌روزرسانی ایجنت": "Agent updated",
    "روشن‌کردن نود": "Node started",
    "توقف نود": "Node stopped",
    "ری‌استارت نود": "Node restarted",
    "مشاهده لاگ نود": "Node logs viewed",
    "<div class=\"chart-empty\">هنوز داده‌ای ثبت نشده است؛ پس از چند نمونه‌گیری نمودار نمایش داده می‌شود.</div>": "<div class=\"chart-empty\">No data has been recorded yet; the chart will appear after a few samples.</div>",
    "<div class=\"chart-legend\">{0}</div>\n      <svg class=\"chart\" viewBox=\"0 0 {1} {2}\" role=\"img\" aria-label=\"نمودار تاریخی\">\n        {3}{4}{5}\n      </svg>": "<div class=\"chart-legend\">{0}</div>\n      <svg class=\"chart\" viewBox=\"0 0 {1} {2}\" role=\"img\" aria-label=\"Historical chart\">\n        {3}{4}{5}\n      </svg>",
    "؛ ": ", ",
    "خطای سرور (کد {0})": "Server error (code {0})",
    "<button type=\"button\" class=\"modal-close\" data-action=\"close-modal\" aria-label=\"بستن\" title=\"بستن\">✕</button>": "<button type=\"button\" class=\"modal-close\" data-action=\"close-modal\" aria-label=\"Close\" title=\"Close\">✕</button>",
    "تأیید عملیات": "Confirm action",
    "تأیید": "Confirm",
    "انصراف": "Cancel",
    "داشبورد": "Dashboard",
    "سرورها": "Servers",
    "نودها": "Nodes",
    "فعالیت": "Activity",
    "تنظیمات": "Settings",
    "نمای کلی سرورها، نودها و ترافیک": "Overview of servers, nodes and traffic",
    "مدیریت سرورهای متصل به پنل": "Manage servers connected to the panel",
    "جزئیات سرور": "Server details",
    "همه نودهای شناسایی‌شده روی سرورها": "All nodes discovered on servers",
    "جزئیات نود": "Node details",
    "گزارش فعالیت": "Activity log",
    "رویدادهای اخیر پنل": "Recent panel events",
    "تنظیمات پنل و حساب کاربری": "Panel and account settings",
    "صفحه پیدا نشد": "Page not found",
    "۱۵ دقیقه": "15 min",
    "۱ ساعت": "1 hour",
    "۶ ساعت": "6 hours",
    "۲۴ ساعت": "24 hours",
    "جزئیات سرور #{0}": "Server details #{0}",
    "جزئیات نود · {0}": "Node details · {0}",
    "<div class=\"layout\">\n        <aside class=\"sidebar\">\n          <div class=\"brand\">\n            <img src=\"{0}/favicon.svg\" alt=\"\">\n            <div><div class=\"brand-name\">NodeGuard</div><span class=\"brand-sub\">پنل مدیریت نودها</span></div>\n          </div>\n          <nav class=\"nav\" aria-label=\"ناوبری اصلی\">{1}</nav>\n          <div class=\"sidebar-foot\">\n            <div class=\"user-chip\"><span class=\"avatar\">{2}</span><div style=\"min-width:0\"><div style=\"color:var(--text);overflow:hidden;text-overflow:ellipsis\">{3}</div><div class=\"text-sm muted\">مدیر پنل</div></div></div>\n            <button type=\"button\" class=\"btn btn-sm btn-ghost btn-block\" data-action=\"logout\">{4} خروج از حساب</button>\n          </div>\n        </aside>\n        <div class=\"main\">\n          <header class=\"topbar\">\n            <div style=\"min-width:0\"><h1 id=\"page-title\">داشبورد</h1><div class=\"sub\" id=\"page-sub\"></div></div>\n            <div class=\"topbar-tools\">\n              {5}\n              <div class=\"topbar-status\">\n                <span class=\"live-dot\" id=\"live-dot\"></span><span id=\"sync-text\">در حال همگام‌سازی…</span>\n                <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\" title=\"بروزرسانی\" aria-label=\"بروزرسانی\">{6}</button>\n              </div>\n            </div>\n          </header>\n          <main id=\"view\"></main>\n        </div>\n      </div>\n      <nav class=\"bottom-nav\" aria-label=\"ناوبری موبایل\">{7}</nav>": "<div class=\"layout\">\n        <aside class=\"sidebar\">\n          <div class=\"brand\">\n            <img src=\"{0}/favicon.svg\" alt=\"\">\n            <div><div class=\"brand-name\">NodeGuard</div><span class=\"brand-sub\">Node management panel</span></div>\n          </div>\n          <nav class=\"nav\" aria-label=\"Main navigation\">{1}</nav>\n          <div class=\"sidebar-foot\">\n            <div class=\"user-chip\"><span class=\"avatar\">{2}</span><div style=\"min-width:0\"><div style=\"color:var(--text);overflow:hidden;text-overflow:ellipsis\">{3}</div><div class=\"text-sm muted\">Panel admin</div></div></div>\n            <button type=\"button\" class=\"btn btn-sm btn-ghost btn-block\" data-action=\"logout\">{4} Sign out</button>\n          </div>\n        </aside>\n        <div class=\"main\">\n          <header class=\"topbar\">\n            <div style=\"min-width:0\"><h1 id=\"page-title\">Dashboard</h1><div class=\"sub\" id=\"page-sub\"></div></div>\n            <div class=\"topbar-tools\">\n              {5}\n              <div class=\"topbar-status\">\n                <span class=\"live-dot\" id=\"live-dot\"></span><span id=\"sync-text\">Syncing…</span>\n                <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\" title=\"Refresh\" aria-label=\"Refresh\">{6}</button>\n              </div>\n            </div>\n          </header>\n          <main id=\"view\"></main>\n        </div>\n      </div>\n      <nav class=\"bottom-nav\" aria-label=\"Mobile navigation\">{7}</nav>",
    "ورود | NodeGuard": "Sign in | NodeGuard",
    "<div class=\"login-page\">\n        <div class=\"login-card\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>پنل مدیریت نودها</small></div>\n          </div>\n          <p class=\"lead\">برای مشاهده و کنترل سرورها و نودها، رمز عبور خود را وارد کنید.</p>\n          <form data-form=\"login\" novalidate>\n            <div class=\"form-error\" id=\"login-error\" role=\"alert\">{2}</div>\n            <div class=\"field\"><label for=\"login-pass\">رمز عبور</label>\n              <input id=\"login-pass\" name=\"password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" autofocus required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">ورود به پنل</button>\n          </form>\n        </div>\n      </div>": "<div class=\"login-page\">\n        <div class=\"login-card\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>Node management panel</small></div>\n          </div>\n          <p class=\"lead\">Enter your password to view and control servers and nodes.</p>\n          <form data-form=\"login\" novalidate>\n            <div class=\"form-error\" id=\"login-error\" role=\"alert\">{2}</div>\n            <div class=\"field\"><label for=\"login-pass\">Password</label>\n              <input id=\"login-pass\" name=\"password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" autofocus required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">Sign in to panel</button>\n          </form>\n        </div>\n      </div>",
    "راه‌اندازی اولیه | NodeGuard": "Initial setup | NodeGuard",
    "توکن راه‌اندازی فعال است؛ اعتبار باقی‌مانده: <b id=\"setup-token-remaining\">{0}</b>": "Setup token is active; time remaining: <b id=\"setup-token-remaining\">{0}</b>",
    "توکن راه‌اندازی فعالی وجود ندارد یا منقضی شده است. روی سرور دستور <code dir=\"ltr\">sudo nodeguard-setup-token</code> را اجرا کنید تا توکن جدید بگیرید، سپس صفحه را بازخوانی کنید.": "There is no active setup token, or it has expired. Run <code dir=\"ltr\">sudo nodeguard-setup-token</code> on the server to get a new token, then reload this page.",
    "<div class=\"login-page\">\n        <div class=\"login-card login-card-wide\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>راه‌اندازی اولیه پنل مدیریت نودها</small></div>\n          </div>\n          <p class=\"lead\">پنل هنوز حساب مدیر ندارد. توکن راه‌اندازی را از خروجی اسکریپت نصب (یا فایل <code dir=\"ltr\">/root/nodeguard-setup-token.txt</code>) بردارید و رمز عبور دلخواه خود را تعریف کنید.</p>\n          <div class=\"setup-status {2}\" id=\"setup-token-status\">\n            {3}\n          </div>\n          <form data-form=\"setup\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\"><label for=\"setup-token\">توکن راه‌اندازی (یک‌بارمصرف، ۱۵ دقیقه اعتبار)</label>\n              <input id=\"setup-token\" name=\"token\" type=\"text\" autocomplete=\"off\" dir=\"ltr\" spellcheck=\"false\" placeholder=\"SETUP_TOKEN\" required></div>\n            <div class=\"field\"><label for=\"setup-password\">رمز عبور</label>\n              <input id=\"setup-password\" name=\"password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              <span class=\"help\">حداقل ۸ کاراکتر.</span></div>\n            <div class=\"field\"><label for=\"setup-password2\">تکرار رمز عبور</label>\n              <input id=\"setup-password2\" name=\"password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">ایجاد حساب مدیر و ورود به پنل</button>\n          </form>\n          <div class=\"login-foot\">پس از تعریف رمز عبور، این توکن باطل می‌شود و ورودهای بعدی فقط با رمز عبور شما انجام می‌شود.</div>\n        </div>\n      </div>": "<div class=\"login-page\">\n        <div class=\"login-card login-card-wide\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>Initial setup of the node management panel</small></div>\n          </div>\n          <p class=\"lead\">The panel does not have an admin account yet. Get the setup token from the installer output (or the file <code dir=\"ltr\">/root/nodeguard-setup-token.txt</code>) and choose your password.</p>\n          <div class=\"setup-status {2}\" id=\"setup-token-status\">\n            {3}\n          </div>\n          <form data-form=\"setup\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\"><label for=\"setup-token\">Setup token (single-use, valid for 15 minutes)</label>\n              <input id=\"setup-token\" name=\"token\" type=\"text\" autocomplete=\"off\" dir=\"ltr\" spellcheck=\"false\" placeholder=\"SETUP_TOKEN\" required></div>\n            <div class=\"field\"><label for=\"setup-password\">Password</label>\n              <input id=\"setup-password\" name=\"password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              <span class=\"help\">At least 8 characters.</span></div>\n            <div class=\"field\"><label for=\"setup-password2\">Repeat password</label>\n              <input id=\"setup-password2\" name=\"password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">Create admin account and sign in</button>\n          </form>\n          <div class=\"login-foot\">After you set the password, this token becomes invalid and future sign-ins use only your password.</div>\n        </div>\n      </div>",
    "مورد درخواستی پیدا نشد.": "The requested item was not found.",
    "خطا در دریافت اطلاعات از پنل.": "Failed to get data from the panel.",
    "قطع ارتباط با پنل — تلاش مجدد…": "Connection to panel lost — retrying…",
    "در حال همگام‌سازی…": "Syncing…",
    "همگام": "Synced",
    "همگام‌سازی {0} ثانیه پیش": "Synced {0}s ago",
    "همگام‌سازی {0} دقیقه پیش": "Synced {0}m ago",
    "اعتبار توکن راه‌اندازی تمام شد. روی سرور دستور <code dir=\"ltr\">sudo nodeguard-setup-token</code> را اجرا کنید تا توکن جدید بگیرید، سپس صفحه را بازخوانی کنید.": "The setup token has expired. Run <code dir=\"ltr\">sudo nodeguard-setup-token</code> on the server to get a new token, then reload this page.",
    "خطا در انجام عملیات": "Operation failed",
    "موفق": "Success",
    "(خروجی خالی)": "(empty output)",
    "مهلت تمام شد": "Timed out",
    "ناموفق": "Failed",
    "✕ مهلت اجرا تمام شد.": "✕ Execution timed out.",
    "✕ دستور با خطا مواجه شد.": "✕ Command failed.",
    "پاسخی نرسید": "No response",
    "پاسخی از ایجنت دریافت نشد؛ ممکن است سرور آفلاین شده باشد.": "No response from the agent; the server may be offline.",
    "خطای نامشخص": "Unknown error",
    "{0} زمان انتظار برای پاسخ ایجنت به پایان رسید (ممکن است سرور آفلاین شده باشد).": "{0} The wait for the agent's response timed out (the server may be offline).",
    "متنی برای کپی وجود ندارد.": "There is no text to copy.",
    "متن کپی شد.": "Copied to clipboard.",
    "کپی خودکار ناموفق بود؛ متن را دستی انتخاب و کپی کنید.": "Automatic copy failed; select the text and copy it manually.",
    "{0} افزودن سرور جدید": "{0} Add new server",
    "<form data-form=\"create-server\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"srv-name\">نام سرور</label>\n            <input id=\"srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" placeholder=\"مثلاً: Germany-1\" autocomplete=\"off\" required>\n            <span class=\"help\">این نام فقط برای نمایش در پنل است.</span></div>\n          <div class=\"field\"><label for=\"srv-notes\">یادداشت (اختیاری)</label>\n            <input id=\"srv-notes\" name=\"notes\" type=\"text\" maxlength=\"400\" placeholder=\"مثلاً: مکان، ارائه‌دهنده، توضیح\"></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"insecure\"><span>پنل گواهی TLS معتبر ندارد (self-signed)\n            <span class=\"help\">در صورت فعال بودن، به curl گزینه <span class=\"mono\">-k</span> و به ایجنت <span class=\"mono\">--insecure</span> اضافه می‌شود. برای پنل HTTPS با گواهی معتبر این گزینه را خاموش بگذارید.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ایجاد سرور و دریافت دستور نصب</button>\n          </div>\n        </form>": "<form data-form=\"create-server\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"srv-name\">Server name</label>\n            <input id=\"srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" placeholder=\"e.g. Germany-1\" autocomplete=\"off\" required>\n            <span class=\"help\">This name is only used for display in the panel.</span></div>\n          <div class=\"field\"><label for=\"srv-notes\">Notes (optional)</label>\n            <input id=\"srv-notes\" name=\"notes\" type=\"text\" maxlength=\"400\" placeholder=\"e.g. location, provider, description\"></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"insecure\"><span>The panel does not have a valid TLS certificate (self-signed)\n            <span class=\"help\">When enabled, <span class=\"mono\">-k</span> is added to curl and <span class=\"mono\">--insecure</span> to the agent. Turn this off for an HTTPS panel with a valid certificate.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">Cancel</button>\n            <button type=\"submit\" class=\"btn btn-primary\">Create server and get install command</button>\n          </div>\n        </form>",
    "{0} نصب ایجنت روی سرور «{1}»": "{0} Install agent on server “{1}”",
    "توکن قبلی باطل می‌شود و اتصال فعلی ایجنت تا اجرای دستور جدید قطع خواهد شد.": "The previous token becomes invalid and the agent's current connection is cut off until the new command is run.",
    "با ساخت توکن جدید، توکن قبلی (در صورت وجود) باطل می‌شود.": "Creating a new token invalidates the previous one (if any).",
    "<div class=\"banner ok\"><span class=\"b-ico\">✓</span><div>سرور در پنل ثبت شد. برای اتصال، دستور زیر را روی <b>سرور مقصد</b> (همان سروری که PasarGuard یا Rebecca روی آن نصب است) با دسترسی root اجرا کنید. ایجنت فقط از سمت سرور به پنل متصل می‌شود و نیازی به باز کردن پورت ورودی روی سرور مقصد نیست.</div></div>\n        <div class=\"code-head\"><span class=\"field-label\">دستور نصب یک‌خطی</span>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"copy\" data-copy-target=\"install-command\">{0} کپی</button></div>\n        <div class=\"code-wrap\"><pre class=\"code-block\" id=\"install-command\">{1}</pre></div>\n        <div class=\"flex-between mt-1 text-sm muted\"><span>اعتبار توکن نصب تا {2} (یک‌بارمصرف)</span><span>سرور #{3}</span></div>\n        <div class=\"divider\"></div>\n        <label class=\"check-row\"><input type=\"checkbox\" id=\"install-insecure\" {4}><span>گواهی TLS پنل معتبر نیست (افزودن <span class=\"mono\">-k</span> و <span class=\"mono\">--insecure</span>)\n          <span class=\"help\">اگر پنل با HTTPS و گواهی self-signed در دسترس است این گزینه را فعال کنید و روی «ساخت توکن جدید» بزنید.</span></span></label>\n        <div class=\"flex\">\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"regen-install\" data-server-id=\"{5}\">{6} ساخت توکن جدید با این تنظیم</button>\n          <span class=\"muted text-sm\">{7}</span>\n        </div>\n        <ul class=\"concept-list mt-2\">\n          <li><span class=\"step-num\">۱</span><span>با کاربر root وارد سرور مقصد شوید (از طریق SSH یا کنسول ارائه‌دهنده).</span></li>\n          <li><span class=\"step-num\">۲</span><span>دستور بالا را کپی و اجرا کنید؛ اسکریپت، ایجنت را در <span class=\"mono\">/opt/nodeguard-agent</span> نصب کرده و سرویس <span class=\"mono\">nodeguard-agent</span> را راه‌اندازی می‌کند.</span></li>\n          <li><span class=\"step-num\">۳</span><span>به همین پنل برگردید؛ سرور تا چند ثانیه «آنلاین» می‌شود و نودهای PasarGuard (داکر) و Rebecca (باینری یا داکر) به‌صورت خودکار شناسایی می‌شوند.</span></li>\n        </ul>": "<div class=\"banner ok\"><span class=\"b-ico\">✓</span><div>The server was registered in the panel. To connect it, run the command below on the <b>target server</b> (the server where PasarGuard or Rebecca is installed) with root access. The agent connects to the panel only from the server side; there is no need to open an inbound port on the target server.</div></div>\n        <div class=\"code-head\"><span class=\"field-label\">One-line install command</span>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"copy\" data-copy-target=\"install-command\">{0} Copy</button></div>\n        <div class=\"code-wrap\"><pre class=\"code-block\" id=\"install-command\">{1}</pre></div>\n        <div class=\"flex-between mt-1 text-sm muted\"><span>Install token valid until {2} (single-use)</span><span>Server #{3}</span></div>\n        <div class=\"divider\"></div>\n        <label class=\"check-row\"><input type=\"checkbox\" id=\"install-insecure\" {4}><span>Panel TLS certificate is not valid (add <span class=\"mono\">-k</span> and <span class=\"mono\">--insecure</span>)\n          <span class=\"help\">Enable this if the panel is reachable over HTTPS with a self-signed certificate, then click “Create new token”.</span></span></label>\n        <div class=\"flex\">\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"regen-install\" data-server-id=\"{5}\">{6} Create new token with this setting</button>\n          <span class=\"muted text-sm\">{7}</span>\n        </div>\n        <ul class=\"concept-list mt-2\">\n          <li><span class=\"step-num\">1</span><span>Sign in to the target server as root (via SSH or the provider console).</span></li>\n          <li><span class=\"step-num\">2</span><span>Copy and run the command above; the script installs the agent in <span class=\"mono\">/opt/nodeguard-agent</span> and starts the <span class=\"mono\">nodeguard-agent</span> service.</span></li>\n          <li><span class=\"step-num\">3</span><span>Return to this panel; within a few seconds the server becomes “Online” and PasarGuard (Docker) and Rebecca (binary or Docker) nodes are discovered automatically.</span></li>\n        </ul>",
    "<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">بستن</button>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"copy\" data-copy-target=\"install-command\">{0} کپی دستور نصب</button>": "<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">Close</button>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"copy\" data-copy-target=\"install-command\">{0} Copy install command</button>",
    "نام سرور را وارد کنید.": "Enter the server name.",
    "سرور «{0}» ساخته شد. حالا دستور نصب را روی آن اجرا کنید.": "Server “{0}” was created. Now run the install command on it.",
    "سرور پیدا نشد؛ صفحه را بروزرسانی کنید.": "Server not found; refresh the page.",
    "{0} ویرایش سرور": "{0} Edit server",
    "<form data-form=\"edit-server\" data-server-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"edit-srv-name\">نام سرور</label>\n            <input id=\"edit-srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" value=\"{1}\" required></div>\n          <div class=\"field\"><label for=\"edit-srv-notes\">یادداشت</label>\n            <textarea id=\"edit-srv-notes\" name=\"notes\" maxlength=\"400\" style=\"font-family:inherit;min-height:70px\">{2}</textarea></div>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ذخیره تغییرات</button>\n          </div>\n        </form>": "<form data-form=\"edit-server\" data-server-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"edit-srv-name\">Server name</label>\n            <input id=\"edit-srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" value=\"{1}\" required></div>\n          <div class=\"field\"><label for=\"edit-srv-notes\">Notes</label>\n            <textarea id=\"edit-srv-notes\" name=\"notes\" maxlength=\"400\" style=\"font-family:inherit;min-height:70px\">{2}</textarea></div>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">Cancel</button>\n            <button type=\"submit\" class=\"btn btn-primary\">Save changes</button>\n          </div>\n        </form>",
    "اطلاعات سرور ذخیره شد.": "Server details saved.",
    "با ساخت توکن جدید برای سرور «{0}»، توکن فعلی ایجنت باطل می‌شود و ارتباط ایجنت با پنل قطع خواهد شد. برای اتصال مجدد باید دستور نصب جدید را روی آن سرور اجرا کنید.": "Creating a new token for server “{0}” invalidates the current agent token and disconnects the agent from the panel. To reconnect, run the new install command on that server.",
    "ساخت توکن جدید": "New token",
    "توکن نصب جدید ساخته شد؛ توکن قبلی باطل شد.": "New install token created; the previous token was invalidated.",
    "سرور «{0}» به همراه همه نودها، تنظیمات محدودیت و تاریخچه آن از پنل حذف می‌شود. ایجنت روی آن سرور دیگر متصل نخواهد شد.<br><br><span class=\"muted\">این عملیات برگشت‌پذیر نیست. برای حذف کامل، سرویس ایجنت را روی خود سرور هم متوقف کنید: <span class=\"mono\">systemctl disable --now nodeguard-agent</span></span>": "Server “{0}” along with all its nodes, limit settings and history will be removed from the panel. Its agent will no longer connect.<br><br><span class=\"muted\">This action is irreversible. For a complete removal, also stop the agent service on the server itself: <span class=\"mono\">systemctl disable --now nodeguard-agent</span></span>",
    "سرور «{0}» حذف شد.": "Server “{0}” deleted.",
    "درخواست اسکن نودها ارسال شد…": "Node scan request sent…",
    "اسکن نودها انجام شد.{0}": "Node scan completed.{0}",
    "اسکن نودها ناموفق بود:": "Node scan failed:",
    "درخواست به‌روزرسانی ایجنت ارسال شد…": "Agent update request sent…",
    "ایجنت به آخرین نسخه به‌روزرسانی شد.": "The agent was updated to the latest version.",
    "به‌روزرسانی ایجنت ناموفق بود:": "Agent update failed:",
    "{0} ترمینال شل — {1}": "{0} Shell terminal — {1}",
    "<form data-form=\"shell-run\" data-server-id=\"{0}\" novalidate>\n          <div class=\"banner warn\"><span class=\"b-ico\">!</span><div>دستور با کاربر <b>root</b> روی سرور اجرا می‌شود؛ با دقت عمل کنید. خروجی دستور به‌صورت متن ساده نمایش داده می‌شود و مهلت اجرا حداکثر ۶۰ ثانیه است.</div></div>\n          <div class=\"field\"><label for=\"shell-command\">دستور</label>\n            <textarea id=\"shell-command\" name=\"command\" rows=\"3\" spellcheck=\"false\" placeholder=\"مثلاً: docker ps --format '{{.Names}} {{.Status}}'\"></textarea></div>\n          <div class=\"flex\" style=\"align-items:flex-end\">\n            <div class=\"field\" style=\"width:130px;margin-bottom:0\"><label for=\"shell-timeout\">مهلت (ثانیه)</label>\n              <input id=\"shell-timeout\" name=\"timeout\" type=\"number\" min=\"1\" max=\"60\" step=\"1\" value=\"30\" dir=\"ltr\"></div>\n            <button type=\"submit\" class=\"btn btn-primary\">{1} اجرا</button>\n          </div>\n          <div class=\"form-error mt-1\"></div>\n          <div class=\"code-head mt-1\"><span class=\"muted text-sm\">خروجی</span><span id=\"shell-status\" class=\"muted text-sm\">—</span></div>\n          <pre class=\"code-block shell-output\" id=\"shell-output\">هنوز دستوری اجرا نشده است.</pre>\n        </form>": "<form data-form=\"shell-run\" data-server-id=\"{0}\" novalidate>\n          <div class=\"banner warn\"><span class=\"b-ico\">!</span><div>The command runs as <b>root</b> on the server; act carefully. The output is shown as plain text and the timeout is at most 60 seconds.</div></div>\n          <div class=\"field\"><label for=\"shell-command\">Command</label>\n            <textarea id=\"shell-command\" name=\"command\" rows=\"3\" spellcheck=\"false\" placeholder=\"e.g. docker ps --format '{{.Names}} {{.Status}}'\"></textarea></div>\n          <div class=\"flex\" style=\"align-items:flex-end\">\n            <div class=\"field\" style=\"width:130px;margin-bottom:0\"><label for=\"shell-timeout\">Timeout (s)</label>\n              <input id=\"shell-timeout\" name=\"timeout\" type=\"number\" min=\"1\" max=\"60\" step=\"1\" value=\"30\" dir=\"ltr\"></div>\n            <button type=\"submit\" class=\"btn btn-primary\">{1} Run</button>\n          </div>\n          <div class=\"form-error mt-1\"></div>\n          <div class=\"code-head mt-1\"><span class=\"muted text-sm\">Output</span><span id=\"shell-status\" class=\"muted text-sm\">—</span></div>\n          <pre class=\"code-block shell-output\" id=\"shell-output\">No command has been run yet.</pre>\n        </form>",
    "<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">بستن</button>": "<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">Close</button>",
    "دستور را وارد کنید.": "Enter a command.",
    "⏳ در حال ارسال دستور به ایجنت…": "⏳ Sending command to the agent…",
    "در حال اجرا…": "Running…",
    "ارسال دستور ناموفق بود.": "Failed to send the command.",
    "⏳ ایجنت دستور را دریافت کرد و در حال اجراست…": "⏳ The agent received the command and is running it…",
    "زمان انتظار برای پاسخ ایجنت به پایان رسید؛ ممکن است سرور آفلاین شده باشد یا دستور هنوز در حال اجرا باشد.": "The wait for the agent's response timed out; the server may be offline or the command may still be running.",
    "توقف خودکار ({0})": "Automatic stop ({0})",
    "سقف ترافیک پر شده": "Traffic cap reached",
    "ایجنت در اولین فرصت نود را متوقف می‌کند.": "The agent will stop the node as soon as possible.",
    "اعمال خودکار خاموش است؛ نود متوقف نمی‌شود.": "Auto-enforce is off; the node will not be stopped.",
    "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>مصرف این نود از سقف تعیین‌شده ({0}) گذشته است. {1} برای ادامه، سقف را افزایش دهید یا ترافیک را ریست کنید.</div></div>": "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>This node's usage has exceeded the configured cap ({0}). {1} To continue, raise the cap or reset the traffic.</div></div>",
    "محدودیت زمانی تمام شده": "Time limit elapsed",
    "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>زمان مجاز این نود ({0}) به پایان رسیده است. {1} برای ادامه، تاریخ انقضا را تمدید کنید یا محدودیت زمانی را بردارید.</div></div>": "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>The allowed time for this node ({0}) has ended. {1} To continue, extend the expiry date or remove the time limit.</div></div>",
    "اعمال خودکار خاموش": "Auto-enforce off",
    "<div class=\"banner warn\"><span class=\"b-ico\">!</span><div>سقف یا محدودیت زمانی تعیین شده اما «اعمال خودکار» خاموش است؛ ایجنت نود را متوقف نمی‌کند.</div></div>": "<div class=\"banner warn\"><span class=\"b-ico\">!</span><div>A traffic cap or time limit is set, but “Auto-enforce” is off; the agent will not stop the node.</div></div>",
    "در محدوده مجاز": "Within allowed range",
    "بدون محدودیت": "No limit",
    "نود پیدا نشد؛ صفحه را بروزرسانی کنید.": "Node not found; refresh the page.",
    "{0} محدودیت‌ها — {1}": "{0} Limits — {1}",
    "<form data-form=\"node-limits\" data-node-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          {1}\n          <div class=\"form-grid\">\n            <div class=\"field\"><label for=\"lim-alias\">نام نمایشی (اختیاری)</label>\n              <input id=\"lim-alias\" name=\"alias\" type=\"text\" maxlength=\"80\" value=\"{2}\" placeholder=\"{3}\" autocomplete=\"off\">\n              <span class=\"help\">اگر خالی باشد نام اصلی نود نمایش داده می‌شود.</span></div>\n            <div class=\"field\"><label for=\"lim-value\">سقف ترافیک</label>\n              <div class=\"input-row\">\n                <input id=\"lim-value\" name=\"limit_value\" type=\"number\" min=\"0\" step=\"any\" inputmode=\"decimal\" value=\"{4}\" placeholder=\"بدون سقف\" dir=\"ltr\">\n                <select name=\"limit_unit\" aria-label=\"واحد سقف ترافیک\">\n                  <option value=\"GB\" {5}>گیگابایت</option>\n                  <option value=\"TB\" {6}>ترابایت</option>\n                </select>\n              </div>\n              <span class=\"help\">خالی یا ۰ یعنی بدون سقف. مصرف فعلی: {7}</span></div>\n          </div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"expiry_enabled\" id=\"lim-expiry-enabled\" {8}><span>محدودیت زمانی (تاریخ انقضا)\n            <span class=\"help\">پس از این زمان نود به‌صورت خودکار متوقف می‌شود.</span></span></label>\n          <div class=\"field\"><label for=\"lim-expires\">تاریخ و ساعت انقضا</label>\n            <input id=\"lim-expires\" name=\"expires_at\" type=\"datetime-local\" value=\"{9}\">\n            <div class=\"btn-group mt-1\">\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"7\">+ ۷ روز</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"30\">+ ۳۰ روز</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"90\">+ ۹۰ روز</button>\n              <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"expiry-preset\" data-days=\"0\">پاک کردن</button>\n            </div></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"enforce\" id=\"lim-enforce\" {10}><span>اعمال خودکار محدودیت\n            <span class=\"help\">وقتی فعال باشد، ایجنت به‌محض رسیدن به سقف یا گذشتن زمان نود را متوقف می‌کند و پس از افزایش سقف، تمدید یا ریست ترافیک دوباره آن را روشن می‌کند. نودی که دستی متوقف شده باشد روشن نمی‌شود.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ذخیره محدودیت‌ها</button>\n          </div>\n        </form>": "<form data-form=\"node-limits\" data-node-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          {1}\n          <div class=\"form-grid\">\n            <div class=\"field\"><label for=\"lim-alias\">Display name (optional)</label>\n              <input id=\"lim-alias\" name=\"alias\" type=\"text\" maxlength=\"80\" value=\"{2}\" placeholder=\"{3}\" autocomplete=\"off\">\n              <span class=\"help\">If empty, the node's original name is shown.</span></div>\n            <div class=\"field\"><label for=\"lim-value\">Traffic cap</label>\n              <div class=\"input-row\">\n                <input id=\"lim-value\" name=\"limit_value\" type=\"number\" min=\"0\" step=\"any\" inputmode=\"decimal\" value=\"{4}\" placeholder=\"No cap\" dir=\"ltr\">\n                <select name=\"limit_unit\" aria-label=\"Traffic cap unit\">\n                  <option value=\"GB\" {5}>Gigabytes</option>\n                  <option value=\"TB\" {6}>Terabytes</option>\n                </select>\n              </div>\n              <span class=\"help\">Empty or 0 means no cap. Current usage: {7}</span></div>\n          </div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"expiry_enabled\" id=\"lim-expiry-enabled\" {8}><span>Time limit (expiry date)\n            <span class=\"help\">The node is stopped automatically after this time.</span></span></label>\n          <div class=\"field\"><label for=\"lim-expires\">Expiry date and time</label>\n            <input id=\"lim-expires\" name=\"expires_at\" type=\"datetime-local\" value=\"{9}\">\n            <div class=\"btn-group mt-1\">\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"7\">+ 7 days</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"30\">+ 30 days</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"90\">+ 90 days</button>\n              <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"expiry-preset\" data-days=\"0\">Clear</button>\n            </div></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"enforce\" id=\"lim-enforce\" {10}><span>Auto-enforce limits\n            <span class=\"help\">When enabled, the agent stops the node as soon as the cap is reached or the time expires, and starts it again after the cap is raised, the expiry is extended or traffic is reset. A node stopped manually is not started automatically.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">Cancel</button>\n            <button type=\"submit\" class=\"btn btn-primary\">Save limits</button>\n          </div>\n        </form>",
    "سقف ترافیک باید عددی بزرگ‌تر یا مساوی صفر باشد.": "Traffic cap must be a number greater than or equal to zero.",
    "سقف ترافیک بیش از حد بزرگ است.": "Traffic cap is too large.",
    "تاریخ و ساعت انقضا را مشخص کنید یا گزینه محدودیت زمانی را بردارید.": "Specify the expiry date and time or uncheck the time limit option.",
    "تاریخ انقضا نامعتبر است.": "Invalid expiry date.",
    "محدودیت ذخیره شد؛ محدودیت همچنان فعال است و نود متوقف می‌ماند.": "Limits saved; the limit is still active and the node remains stopped.",
    "محدودیت ذخیره شد؛ نود تا چند لحظه دیگر توسط ایجنت متوقف می‌شود.": "Limits saved; the agent will stop the node shortly.",
    "محدودیت ذخیره شد؛ تا زمانی که محدودیت برداشته نشود نود روشن نمی‌شود.": "Limits saved; the node will not start until the limit is removed.",
    "محدودیت‌های نود ذخیره شد.": "Node limits saved.",
    "روشن‌کردن": "Start",
    "توقف": "Stop",
    "ری‌استارت": "Restart",
    "دستور {0} نود «{1}» ارسال شد؛ در انتظار پاسخ ایجنت…": "The {0} command for node “{1}” was sent; waiting for the agent's response…",
    "نود «{0}»: {1} با موفقیت انجام شد.": "Node “{0}”: {1} succeeded.",
    "پاسخی از ایجنت دریافت نشد.": "No response received from the agent.",
    "{0} نود «{1}» ناموفق بود: {2}": "{0} of node “{1}” failed: {2}",
    "{0} نود": "{0} nodes",
    "نود «{0}» متوقف شود؟ کاربران متصل به این نود قطع می‌شوند. توقف دستی با توقف خودکار محدودیت تفاوت دارد: پس از برداشتن محدودیت‌ها نود به‌صورت خودکار روشن نمی‌شود.": "Stop node “{0}”? Users connected to this node will be disconnected. A manual stop differs from an automatic limit stop: the node will not start automatically after limits are removed.",
    "نود «{0}» ری‌استارت شود؟ اتصال کاربران این نود برای چند لحظه قطع می‌شود.": "Restart node “{0}”? Connections of this node's users will be interrupted for a moment.",
    "ریست شمارنده ترافیک": "Reset traffic counter",
    "شمارنده مصرف نود «{0}» از همین لحظه از صفر شروع می‌شود.<br><br><span class=\"muted\">شمارنده‌های ترافیک Xray روی خود نود پاک نمی‌شوند؛ فقط مبنای محاسبه در پنل جابه‌جا می‌شود. اگر نود به‌دلیل سقف ترافیک به‌صورت خودکار متوقف شده باشد، پس از رسیدن مبنای جدید به ایجنت (در صورت فعال بودن اعمال خودکار و باقی‌بودن سقف) دوباره روشن می‌شود.</span>": "The usage counter for node “{0}” restarts from zero as of now.<br><br><span class=\"muted\">Xray traffic counters on the node itself are not cleared; only the calculation baseline in the panel is shifted. If the node was stopped automatically because of the traffic cap, it will start again once the new baseline reaches the agent (if auto-enforce is on and the cap still remains).</span>",
    "ریست ترافیک": "Reset traffic",
    "شمارنده ترافیک ریست شد.": "Traffic counter reset.",
    "{0} لاگ‌ها — {1}": "{0} Logs — {1}",
    "<div class=\"log-toolbar\">\n          <label class=\"muted text-sm\" for=\"node-logs-lines\">تعداد خطوط:</label>\n          <select id=\"node-logs-lines\" data-logs-lines>\n            <option value=\"50\">۵۰</option>\n            <option value=\"120\" selected>۱۲۰</option>\n            <option value=\"300\">۳۰۰</option>\n            <option value=\"600\">۶۰۰</option>\n          </select>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"node-logs-reload\" data-node-id=\"{0}\">{1} بروزرسانی</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"copy\" data-copy-target=\"node-logs-output\">{2} کپی</button>\n          <span id=\"node-logs-status\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">—</span>\n        </div>\n        <pre class=\"code-block shell-output\" id=\"node-logs-output\">⏳ در حال دریافت لاگ‌ها…</pre>": "<div class=\"log-toolbar\">\n          <label class=\"muted text-sm\" for=\"node-logs-lines\">Lines:</label>\n          <select id=\"node-logs-lines\" data-logs-lines>\n            <option value=\"50\">50</option>\n            <option value=\"120\" selected>120</option>\n            <option value=\"300\">300</option>\n            <option value=\"600\">600</option>\n          </select>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"node-logs-reload\" data-node-id=\"{0}\">{1} Refresh</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"copy\" data-copy-target=\"node-logs-output\">{2} Copy</button>\n          <span id=\"node-logs-status\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">—</span>\n        </div>\n        <pre class=\"code-block shell-output\" id=\"node-logs-output\">⏳ Fetching logs…</pre>",
    "⏳ در حال دریافت لاگ‌ها…": "⏳ Fetching logs…",
    "زمان انتظار برای دریافت لاگ‌ها به پایان رسید؛ ممکن است سرور آفلاین باشد.": "The wait for logs timed out; the server may be offline.",
    "دریافت لاگ‌ها ناموفق بود.": "Failed to fetch logs.",
    "رمز عبور را وارد کنید.": "Enter the password.",
    "توکن راه‌اندازی را وارد کنید.": "Enter the setup token.",
    "رمز عبور باید حداقل ۸ کاراکتر باشد.": "Password must be at least 8 characters.",
    "تکرار رمز عبور مطابقت ندارد.": "Passwords do not match.",
    "حساب مدیر ساخته شد؛ به NodeGuard خوش آمدید.": "Admin account created; welcome to NodeGuard.",
    "مدت نگهداری تاریخچه باید عددی صحیح بین ۱ تا ۹۰ روز باشد.": "History retention must be a whole number between 1 and 90 days.",
    "بازه ارسال ایجنت باید عددی صحیح بین ۲ تا ۶۰ ثانیه باشد.": "Agent push interval must be a whole number between 2 and 60 seconds.",
    "بازه نمونه‌برداری ترافیک باید بین ۱ تا ۱۰ ثانیه باشد.": "Traffic sampling interval must be between 1 and 10 seconds.",
    "تنظیمات پنل ذخیره شد.": "Panel settings saved.",
    "رمز عبور فعلی را وارد کنید.": "Enter your current password.",
    "رمز عبور جدید باید حداقل ۸ کاراکتر باشد.": "New password must be at least 8 characters.",
    "تکرار رمز عبور جدید مطابقت ندارد.": "New passwords do not match.",
    "رمز عبور با موفقیت تغییر کرد.": "Password changed successfully.",
    "در حال بارگذاری…": "Loading…",
    "<button type=\"button\" class=\"btn btn-primary\" data-action=\"refresh\">{0} تلاش مجدد</button>": "<button type=\"button\" class=\"btn btn-primary\" data-action=\"refresh\">{0} Retry</button>",
    "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">⚠️</div>\n        <h3>خطا در دریافت اطلاعات</h3>\n        <p>{0}</p>\n        {1}\n      </div></div>": "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">⚠️</div>\n        <h3>Failed to load data</h3>\n        <p>{0}</p>\n        {1}\n      </div></div>",
    "<div class=\"range-pills\" role=\"group\" aria-label=\"بازه زمانی\">{0}</div>": "<div class=\"range-pills\" role=\"group\" aria-label=\"Time range\">{0}</div>",
    "<div class=\"muted text-sm\">هنوز نودی برای این سرور شناسایی نشده است؛ سیاست محدودیتی به ایجنت ارسال نمی‌شود.</div>": "<div class=\"muted text-sm\">No nodes have been discovered for this server yet; no limit policy is sent to the agent.</div>",
    "سقف در شمارنده ایجنت: <b>{0}</b>": "Agent counter cap: <b>{0}</b>",
    "انقضا: <b>{0}</b>": "Expiry: <b>{0}</b>",
    "<span class=\"muted\">اعمال خودکار خاموش</span>": "<span class=\"muted\">Auto-enforce off</span>",
    "<span class=\"muted\">بدون سقف و بدون محدودیت زمانی</span>": "<span class=\"muted\">No cap and no time limit</span>",
    "<div class=\"table-wrap\"><table class=\"tbl\"><thead><tr><th>نود (node_key)</th><th>سیاست ارسالی به ایجنت</th></tr></thead><tbody>{0}</tbody></table></div>": "<div class=\"table-wrap\"><table class=\"tbl\"><thead><tr><th>Node (node_key)</th><th>Policy sent to agent</th></tr></thead><tbody>{0}</tbody></table></div>",
    " پس از اجرای دستور نصب و اتصال ایجنت، وضعیت منابع نمایش داده می‌شود.": " Resource status will be shown after the install command is run and the agent connects.",
    "<div class=\"muted text-sm\">هنوز آماری از منابع سرور دریافت نشده است.{0}</div>": "<div class=\"muted text-sm\">No server resource statistics have been received yet.{0}</div>",
    "دیسک /": "Disk /",
    "پردازنده (CPU)": "Processor (CPU)",
    " <small>· {0} هسته</small>": " <small>· {0} cores</small>",
    "<span>بار ۱ دقیقه: {0}</span><span>۵ دقیقه: {1}</span>": "<span>Load 1 min: {0}</span><span>5 min: {1}</span>",
    "حافظه (RAM)": "Memory (RAM)",
    "<span>کل: {0}</span>": "<span>Total: {0}</span>",
    "<span>{0} مصرف‌شده</span>{1}": "<span>{0} used</span>{1}",
    "Swap تعریف نشده است": "Swap is not configured",
    "<span>{0} مصرف‌شده</span>": "<span>{0} used</span>",
    "<span>{0} مصرف‌شده</span><span>{1} آزاد</span>": "<span>{0} used</span><span>{1} free</span>",
    "دیسک داده (/var/lib)": "Data disk (/var/lib)",
    "شبکه سرور": "Server network",
    "<span>دریافت کل: {0}</span><span>ارسال کل: {1}</span>": "<span>Total received: {0}</span><span>Total sent: {1}</span>",
    "بار و آپ‌تایم": "Load & uptime",
    "بار {0} <small>· آپ‌تایم {1}</small>": "Load {0} <small>· Uptime {1}</small>",
    "<small>آپ‌تایم</small> {0}": "<small>Uptime</small> {0}",
    "<span>۱ دقیقه: {0}</span><span>۵ دقیقه: {1}</span><span>۱۵ دقیقه: {2}</span>": "<span>1 min: {0}</span><span>5 min: {1}</span><span>15 min: {2}</span>",
    "هنوز سروری ثبت نشده است": "No servers registered yet",
    "سروری ثبت نشده است": "No servers registered",
    "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🖥️</div>\n        <h3>{0}</h3>\n        <p>برای شروع، یک سرور بسازید و دستور نصب یک‌خطی را روی سرور مقصد (محل نصب PasarGuard یا Rebecca) با دسترسی root اجرا کنید. ایجنت فقط از سمت سرور به پنل متصل می‌شود و نیازی به باز کردن پورت ورودی روی سرور مقصد نیست.</p>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"open-add-server\">{1} افزودن سرور</button>\n      </div></div>": "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🖥️</div>\n        <h3>{0}</h3>\n        <p>To get started, create a server and run the one-line install command on the target server (where PasarGuard or Rebecca is installed) as root. The agent connects to the panel only from the server side; there is no need to open an inbound port on the target server.</p>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"open-add-server\">{1} Add server</button>\n      </div></div>",
    "در حال دریافت اطلاعات از پنل…": "Loading data from the panel…",
    "{0} نود محدودشده": "{0} limited nodes",
    "{0} نود پیدا نشد": "{0} nodes not found",
    "{0} سرور آفلاین": "{0} servers offline",
    "{0} سرور در انتظار اتصال": "{0} servers awaiting connection",
    "در حال اجرا: {0}": "Running: {0}",
    "متوقف: {0}": "Stopped: {0}",
    "پیدا نشد: {0}": "Not found: {0}",
    "محدودشده: {0}": "Limited: {0}",
    " · {0} در انتظار اتصال": " · {0} awaiting connection",
    "{0} آنلاین · {1} آفلاین{2}": "{0} online · {1} offline{2}",
    "هنوز سروری اضافه نشده است": "No servers added yet",
    "پس از اتصال ایجنت، نودها شناسایی می‌شوند": "Nodes will be discovered after the agent connects",
    "همه سرورها و نودها عادی هستند": "All servers and nodes are healthy",
    "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"goto-nodes\" data-status=\"limited\" style=\"margin-top:8px\">مشاهده نودهای محدودشده</button>": "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"goto-nodes\" data-status=\"limited\" style=\"margin-top:8px\">View limited nodes</button>",
    "<div class=\"grid grid-stats\">\n        <div class=\"stat blue\"><span class=\"glow\"></span>\n          <div class=\"label\">{0} سرورها</div>\n          <div class=\"value\">{1}</div>\n          <div class=\"foot\">{2}</div>\n        </div>\n        <div class=\"stat teal\"><span class=\"glow\"></span>\n          <div class=\"label\">{3} نودها</div>\n          <div class=\"value\">{4}</div>\n          <div class=\"foot\">{5}</div>\n        </div>\n        <div class=\"stat violet\"><span class=\"glow\"></span>\n          <div class=\"label\">{6} ترافیک مصرفی</div>\n          <div class=\"value\">{7}</div>\n          <div class=\"foot\">نرخ لحظه‌ای: {8}</div>\n        </div>\n        <div class=\"stat {9}\"><span class=\"glow\"></span>\n          <div class=\"label\">{10} نیازمند توجه</div>\n          <div class=\"value\">{11}</div>\n          <div class=\"foot\">{12}</div>\n          {13}\n        </div>\n      </div>": "<div class=\"grid grid-stats\">\n        <div class=\"stat blue\"><span class=\"glow\"></span>\n          <div class=\"label\">{0} Servers</div>\n          <div class=\"value\">{1}</div>\n          <div class=\"foot\">{2}</div>\n        </div>\n        <div class=\"stat teal\"><span class=\"glow\"></span>\n          <div class=\"label\">{3} Nodes</div>\n          <div class=\"value\">{4}</div>\n          <div class=\"foot\">{5}</div>\n        </div>\n        <div class=\"stat violet\"><span class=\"glow\"></span>\n          <div class=\"label\">{6} Traffic used</div>\n          <div class=\"value\">{7}</div>\n          <div class=\"foot\">Instant rate: {8}</div>\n        </div>\n        <div class=\"stat {9}\"><span class=\"glow\"></span>\n          <div class=\"label\">{10} Needs attention</div>\n          <div class=\"value\">{11}</div>\n          <div class=\"foot\">{12}</div>\n          {13}\n        </div>\n      </div>",
    "{0} سرور · {1} آنلاین": "{0} servers · {1} online",
    "<a class=\"btn btn-sm btn-ghost\" href=\"#/servers\">مشاهده همه</a>": "<a class=\"btn btn-sm btn-ghost\" href=\"#/servers\">View all</a>",
    "<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} سرورها <span class=\"sub\">{1}</span></h2>\n          <div class=\"flex\" style=\"gap:6px\">\n            {2}\n            <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{3} افزودن سرور</button>\n          </div>\n        </div>\n        {4}\n      </div>": "<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} Servers <span class=\"sub\">{1}</span></h2>\n          <div class=\"flex\" style=\"gap:6px\">\n            {2}\n            <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{3} Add server</button>\n          </div>\n        </div>\n        {4}\n      </div>",
    "<a class=\"btn btn-sm btn-ghost\" href=\"#/nodes\">مشاهده همه</a>": "<a class=\"btn btn-sm btn-ghost\" href=\"#/nodes\">View all</a>",
    "<div class=\"muted text-sm mt-1\">و {0} نود دیگر — <a href=\"#/nodes\" style=\"color:var(--blue)\">مشاهده همه نودها</a></div>": "<div class=\"muted text-sm mt-1\">and {0} more nodes — <a href=\"#/nodes\" style=\"color:var(--blue)\">View all nodes</a></div>",
    "<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} نودها <span class=\"sub\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n        {4}\n      </div>": "<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} Nodes <span class=\"sub\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n        {4}\n      </div>",
    "<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>هنوز ایجنت این سرور متصل نشده است؛ دستور نصب را روی سرور اجرا کنید.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} نمایش دستور نصب</button></div></div></div>": "<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>The agent for this server has not connected yet; run the install command on the server.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} Show install command</button></div></div></div>",
    " (آخرین اتصال: {0})": " (Last connection: {0})",
    "<div class=\"banner bad\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>ارتباط ایجنت قطع شده است{0}. اتصال شبکه و سرویس <span class=\"mono\">nodeguard-agent</span> را روی سرور بررسی کنید.</div></div>": "<div class=\"banner bad\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>Agent connection lost{0}. Check the network and the <span class=\"mono\">nodeguard-agent</span> service on the server.</div></div>",
    "<span class=\"chip\">نودها: <b>{0}</b></span>": "<span class=\"chip\">Nodes: <b>{0}</b></span>",
    "<span class=\"chip\">در حال اجرا: <b>{0}</b></span>": "<span class=\"chip\">Running: <b>{0}</b></span>",
    "<span class=\"chip\">محدودشده: <b>{0}</b></span>": "<span class=\"chip\">Limited: <b>{0}</b></span>",
    "<span class=\"chip\">پیدا نشد: <b>{0}</b></span>": "<span class=\"chip\">Not found: <b>{0}</b></span>",
    "<span class=\"chip\">ترافیک مصرفی: <b>{0}</b></span>": "<span class=\"chip\">Traffic used: <b>{0}</b></span>",
    "بدون اطلاعات سرور": "No server information",
    "آخرین اتصال: {0}": "Last connection: {0}",
    "هنوز متصل نشده": "Not connected yet",
    "<div class=\"card server-card\">\n        <div class=\"head\">\n          <div style=\"min-width:0\">\n            <a class=\"name\" href=\"#/servers/{0}\" style=\"color:var(--text)\">{1}</a>\n            <div class=\"meta\">{2}</div>\n          </div>\n          {3}\n        </div>\n        {4}\n        <div class=\"chips\">{5}</div>\n        {6}\n        <div class=\"foot\">\n          <span class=\"muted text-sm\">{7}</span>\n          <span class=\"flex\" style=\"gap:6px\">\n            <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"edit-server\" data-server-id=\"{8}\">{9} ویرایش</button>\n            <a class=\"btn btn-xs\" href=\"#/servers/{10}\">جزئیات و کنترل</a>\n          </span>\n        </div>\n      </div>": "<div class=\"card server-card\">\n        <div class=\"head\">\n          <div style=\"min-width:0\">\n            <a class=\"name\" href=\"#/servers/{0}\" style=\"color:var(--text)\">{1}</a>\n            <div class=\"meta\">{2}</div>\n          </div>\n          {3}\n        </div>\n        {4}\n        <div class=\"chips\">{5}</div>\n        {6}\n        <div class=\"foot\">\n          <span class=\"muted text-sm\">{7}</span>\n          <span class=\"flex\" style=\"gap:6px\">\n            <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"edit-server\" data-server-id=\"{8}\">{9} Edit</button>\n            <a class=\"btn btn-xs\" href=\"#/servers/{10}\">Details &amp; control</a>\n          </span>\n        </div>\n      </div>",
    "<div class=\"section-head\">\n        <h2>{0} سرورهای متصل <span class=\"sub\">{1}</span></h2>\n        <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{2} افزودن سرور</button>\n      </div>": "<div class=\"section-head\">\n        <h2>{0} Connected servers <span class=\"sub\">{1}</span></h2>\n        <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{2} Add server</button>\n      </div>",
    "<div class=\"chart-empty\">در حال دریافت تاریخچه…</div>": "<div class=\"chart-empty\">Loading history…</div>",
    "<div class=\"chart-empty\">در این بازه داده‌ای ثبت نشده است. پس از چند دقیقه اتصال ایجنت، نمودارها نمایش داده می‌شوند.</div>": "<div class=\"chart-empty\">No data has been recorded in this range. Charts appear a few minutes after the agent connects.</div>",
    "دریافت": "Received",
    "ارسال": "Sent",
    "مصرف CPU (درصد)": "CPU usage (%)",
    "مصرف حافظه (درصد)": "Memory usage (%)",
    "ترافیک شبکه سرور (بایت بر ثانیه)": "Server network traffic (bytes/s)",
    "نرخ ترافیک": "Traffic rate",
    "حافظه": "Memory",
    "مصرف تجمعی": "Cumulative usage",
    "نرخ ترافیک (بایت بر ثانیه)": "Traffic rate (bytes/s)",
    "مصرف CPU (درصد از یک هسته)": "CPU usage (% of one core)",
    "حافظه مصرفی": "Memory used",
    "ترافیک مصرفی تجمعی": "Cumulative traffic used",
    "<a class=\"back-link\" href=\"#/servers\">→ بازگشت به سرورها</a>": "<a class=\"back-link\" href=\"#/servers\">← Back to servers</a>",
    "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>سرور پیدا نشد</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/servers\">بازگشت به فهرست سرورها</a>\n        </div></div>": "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>Server not found</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/servers\">Back to server list</a>\n        </div></div>",
    "در حال دریافت اطلاعات سرور…": "Loading server details…",
    "<span class=\"pill pill-muted\">{0} ایجنت {1}</span>": "<span class=\"pill pill-muted\">{0} Agent {1}</span>",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد نودها</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} Scan nodes again</button>",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-shell\" data-server-id=\"{0}\">{1} ترمینال شل</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-shell\" data-server-id=\"{0}\">{1} Shell terminal</button>",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"agent-update\" data-server-id=\"{0}\">{1} به‌روزرسانی ایجنت</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"agent-update\" data-server-id=\"{0}\">{1} Update agent</button>",
    "دستور نصب": "Install command",
    "توکن نصب جدید": "New install token",
    "<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n          </div>\n          <div class=\"sub\">{3}</div>\n        </div>\n        <div class=\"detail-actions\">\n          {4}\n          {5}\n          {6}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"re-enroll\" data-server-id=\"{7}\">{8} {9}</button>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"edit-server\" data-server-id=\"{10}\">{11} ویرایش</button>\n          <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"delete-server\" data-server-id=\"{12}\">{13} حذف</button>\n        </div>\n      </div>": "<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n          </div>\n          <div class=\"sub\">{3}</div>\n        </div>\n        <div class=\"detail-actions\">\n          {4}\n          {5}\n          {6}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"re-enroll\" data-server-id=\"{7}\">{8} {9}</button>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"edit-server\" data-server-id=\"{10}\">{11} Edit</button>\n          <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"delete-server\" data-server-id=\"{12}\">{13} Delete</button>\n        </div>\n      </div>",
    "<div class=\"banner warn\"><span class=\"b-ico\">!</span><div><b>ایجنت این سرور هنوز متصل نشده است.</b> دستور نصب یک‌خطی را روی سرور مقصد (همان سروری که PasarGuard یا Rebecca روی آن نصب است) با دسترسی root اجرا کنید. پس از اجرا، ایجنت وضعیت سرور و نودها را به پنل می‌فرستد و نودها به‌صورت خودکار شناسایی می‌شوند.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} نمایش دستور نصب</button></div></div></div>": "<div class=\"banner warn\"><span class=\"b-ico\">!</span><div><b>The agent for this server has not connected yet.</b> Run the one-line install command on the target server (the server where PasarGuard or Rebecca is installed) as root. Once it runs, the agent sends the server and node status to the panel and nodes are discovered automatically.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} Show install command</button></div></div></div>",
    " آخرین اتصال: {0} ({1}).": " Last connection: {0} ({1}).",
    "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div><b>ارتباط ایجنت این سرور قطع شده است.</b>{0} تا زمانی که ایجنت دوباره متصل نشود، وضعیت نودها به‌روزرسانی نمی‌شود و کنترل نودها، ترمینال شل، لاگ‌ها و اسکن نودها در دسترس نیست. اتصال شبکه سرور و سرویس <span class=\"mono\">nodeguard-agent</span> را بررسی کنید.</div></div>": "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div><b>The agent connection for this server has been lost.</b>{0} Until the agent reconnects, node status is not updated and node control, shell terminal, logs and node scanning are unavailable. Check the server's network connection and the <span class=\"mono\">nodeguard-agent</span> service.</div></div>",
    "آخرین به‌روزرسانی: {0}": "Last update: {0}",
    "هنوز داده‌ای دریافت نشده": "No data received yet",
    "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} منابع سرور</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} Server resources</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n      </div>",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} مصارف تاریخی سرور</h2>{1}</div>\n        {2}\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Server usage history</h2>{1}</div>\n        {2}\n      </div>",
    "پس از اتصال ایجنت، نودهای PasarGuard (داکر) و Rebecca (باینری systemd یا داکر) به‌صورت خودکار شناسایی می‌شوند.": "After the agent connects, PasarGuard (Docker) and Rebecca (systemd binary or Docker) nodes are discovered automatically.",
    "اگر روی این سرور PasarGuard یا Rebecca نصب است، «اسکن مجدد نودها» را بزنید.": "If PasarGuard or Rebecca is installed on this server, click “Scan nodes again”.",
    "پس از اتصال مجدد ایجنت، نودها به‌صورت خودکار شناسایی می‌شوند.": "Nodes are discovered automatically once the agent reconnects.",
    "<button type=\"button\" class=\"btn btn-primary\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد نودها</button>": "<button type=\"button\" class=\"btn btn-primary\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} Scan nodes again</button>",
    "<div class=\"empty\">\n        <div class=\"e-ico\">📦</div>\n        <h3>نودی برای این سرور شناسایی نشده است</h3>\n        <p>{0}</p>\n        {1}\n      </div>": "<div class=\"empty\">\n        <div class=\"e-ico\">📦</div>\n        <h3>No nodes discovered for this server</h3>\n        <p>{0}</p>\n        {1}\n      </div>",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} Scan again</button>",
    "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} نودهای این سرور <span class=\"hint\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} Nodes on this server <span class=\"hint\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n      </div>",
    "نام سرور": "Server name",
    "یادداشت": "Notes",
    "آدرس IP": "IP address",
    "نام میزبان": "Hostname",
    "سیستم‌عامل": "Operating system",
    "کرنل": "Kernel",
    "معماری": "Architecture",
    "نسخه ایجنت": "Agent version",
    "بازه ارسال ایجنت": "Agent push interval",
    "آخرین اتصال": "Last connection",
    "<span class=\"muted\">هنوز متصل نشده</span>": "<span class=\"muted\">Not connected yet</span>",
    "زمان ثبت در پنل": "Registered in panel",
    "شناسه سرور": "Server ID",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} اطلاعات سرور</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Server information</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n      </div>",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} سیاست‌های محدودیت ارسالی به ایجنت</h2><span class=\"hint\">در پاسخ هر heartbeat ارسال می‌شود</span></div>\n        {1}\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Limit policies sent to the agent</h2><span class=\"hint\">Sent in each heartbeat response</span></div>\n        {1}\n      </div>",
    "<button type=\"button\" class=\"btn btn-xs\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\" title=\"ری‌استارت نود\">{1} ری‌استارت</button>": "<button type=\"button\" class=\"btn btn-xs\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\" title=\"Restart node\">{1} Restart</button>",
    "<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{0}\" title=\"توقف نود\">{1} توقف</button>": "<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{0}\" title=\"Stop node\">{1} Stop</button>",
    "<button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\" title=\"روشن‌کردن نود\">{1} روشن</button>": "<button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\" title=\"Start node\">{1} Start</button>",
    "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-logs\" data-node-id=\"{0}\" title=\"مشاهده لاگ‌ها\">{1} لاگ</button>": "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-logs\" data-node-id=\"{0}\" title=\"View logs\">{1} Logs</button>",
    "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\" title=\"محدودیت ترافیک و زمان\">{1} محدودیت</button>": "<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\" title=\"Traffic and time limits\">{1} Limits</button>",
    "<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\" title=\"حذف نود\">{1} حذف</button>": "<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\" title=\"Delete node\">{1} Delete</button>",
    "<button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\">{1} حذف نود</button>": "<button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\">{1} Delete node</button>",
    "در آخرین اسکن دیده نشد": "Not seen in the last scan",
    "<td data-label=\"ترافیک مصرفی\"><span class=\"muted\">—</span><div class=\"cell-sub\">داده ترافیک دریافت نشده</div></td>": "<td data-label=\"Traffic used\"><span class=\"muted\">—</span><div class=\"cell-sub\">Traffic data not received</div></td>",
    " · باقی: {0}": " · Remaining: {0}",
    " · سقف تمام شده": " · Cap reached",
    "<td data-label=\"ترافیک مصرفی\" style=\"min-width:165px\">\n          <div class=\"cell-num\">{0} <span class=\"muted\">/ {1}</span></div>\n          <div class=\"mt-1\">{2}</div>\n          <div class=\"cell-sub\">{3} از سقف{4}</div>\n        </td>": "<td data-label=\"Traffic used\" style=\"min-width:165px\">\n          <div class=\"cell-num\">{0} <span class=\"muted\">/ {1}</span></div>\n          <div class=\"mt-1\">{2}</div>\n          <div class=\"cell-sub\">{3} of cap{4}</div>\n        </td>",
    "<td data-label=\"ترافیک مصرفی\" style=\"min-width:120px\">\n          <div class=\"cell-num\">{0}</div>\n          <div class=\"cell-sub\">بدون سقف ترافیک</div>\n        </td>": "<td data-label=\"Traffic used\" style=\"min-width:120px\">\n          <div class=\"cell-num\">{0}</div>\n          <div class=\"cell-sub\">No traffic cap</div>\n        </td>",
    "<td data-label=\"انقضا\"><span class=\"muted\">بدون محدودیت زمانی</span></td>": "<td data-label=\"Expiry\"><span class=\"muted\">No time limit</span></td>",
    "<td class=\"actions\"><div class=\"flex\" style=\"gap:5px;flex-wrap:nowrap\">\n          <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\">{1} محدودیت</button>\n          <a class=\"btn btn-xs btn-ghost\" href=\"#/nodes/{2}\">جزئیات</a>\n        </div></td>": "<td class=\"actions\"><div class=\"flex\" style=\"gap:5px;flex-wrap:nowrap\">\n          <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\">{1} Limits</button>\n          <a class=\"btn btn-xs btn-ghost\" href=\"#/nodes/{2}\">Details</a>\n        </div></td>",
    "هنوز نودی شناسایی نشده است": "No nodes discovered yet",
    "پس از اتصال ایجنت یک سرور و نصب PasarGuard (داکر) یا Rebecca (باینری systemd یا داکر) روی آن، نودها به‌صورت خودکار در اینجا نمایش داده می‌شوند.": "Once an agent connects and PasarGuard (Docker) or Rebecca (systemd binary or Docker) is installed on a server, its nodes appear here automatically.",
    "نود": "Node",
    "سرور": "Server",
    "وضعیت": "Status",
    "ترافیک مصرفی": "Traffic used",
    "نرخ لحظه‌ای": "Instant rate",
    "منابع": "Resources",
    "انقضا": "Expiry",
    "عملیات": "Actions",
    "نمایش {0} از {1} نود": "Showing {0} of {1} nodes",
    "<a class=\"btn btn-sm\" href=\"#/servers\">مشاهده سرورها</a>": "<a class=\"btn btn-sm\" href=\"#/servers\">View servers</a>",
    "<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div>\n          <h3>نودی با این فیلترها پیدا نشد</h3>\n          <p>فیلترها را تغییر دهید یا پاک کنید تا همه نودها نمایش داده شوند.</p>\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"nodes-clear-filters\">{0} پاک‌کردن فیلترها</button>\n        </div></div>": "<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div>\n          <h3>No nodes match these filters</h3>\n          <p>Change or clear the filters to show all nodes.</p>\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"nodes-clear-filters\">{0} Clear filters</button>\n        </div></div>",
    "همه انواع": "All types",
    "همه وضعیت‌ها": "All statuses",
    "متوقف با محدودیت": "Stopped by limit",
    "رسیده به سقف یا انقضا": "Cap or expiry reached",
    "<div class=\"card\" style=\"padding:14px 16px\">\n        <div class=\"flex\" style=\"flex-wrap:wrap;gap:10px;align-items:center\">\n          <div class=\"search-box\" style=\"margin:0;min-width:210px\">\n            <input id=\"filter-q\" type=\"search\" data-filter=\"q\" placeholder=\"جستجو در نام، کلید یا سرور…\" value=\"{0}\" autocomplete=\"off\" aria-label=\"جستجو در نودها\">\n          </div>\n          <select id=\"filter-server\" data-filter=\"server\" aria-label=\"فیلتر سرور\" style=\"width:auto;max-width:220px\">\n            <option value=\"\">همه سرورها</option>{1}\n          </select>\n          <select id=\"filter-kind\" data-filter=\"kind\" aria-label=\"فیلتر نوع نود\" style=\"width:auto;max-width:170px\">{2}</select>\n          <select id=\"filter-status\" data-filter=\"status\" aria-label=\"فیلتر وضعیت نود\" style=\"width:auto;max-width:220px\">{3}</select>\n          <button type=\"button\" id=\"nodes-clear-btn\" class=\"btn btn-sm btn-ghost\" data-action=\"nodes-clear-filters\" style=\"{4}\">{5} پاک‌کردن فیلترها</button>\n          <span id=\"nodes-result-count\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">{6}</span>\n        </div>\n      </div>\n      <div class=\"mt-2\" id=\"nodes-table-wrap\">{7}</div>": "<div class=\"card\" style=\"padding:14px 16px\">\n        <div class=\"flex\" style=\"flex-wrap:wrap;gap:10px;align-items:center\">\n          <div class=\"search-box\" style=\"margin:0;min-width:210px\">\n            <input id=\"filter-q\" type=\"search\" data-filter=\"q\" placeholder=\"Search by name, key or server…\" value=\"{0}\" autocomplete=\"off\" aria-label=\"Search nodes\">\n          </div>\n          <select id=\"filter-server\" data-filter=\"server\" aria-label=\"Filter by server\" style=\"width:auto;max-width:220px\">\n            <option value=\"\">All servers</option>{1}\n          </select>\n          <select id=\"filter-kind\" data-filter=\"kind\" aria-label=\"Filter by node type\" style=\"width:auto;max-width:170px\">{2}</select>\n          <select id=\"filter-status\" data-filter=\"status\" aria-label=\"Filter by node status\" style=\"width:auto;max-width:220px\">{3}</select>\n          <button type=\"button\" id=\"nodes-clear-btn\" class=\"btn btn-sm btn-ghost\" data-action=\"nodes-clear-filters\" style=\"{4}\">{5} Clear filters</button>\n          <span id=\"nodes-result-count\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">{6}</span>\n        </div>\n      </div>\n      <div class=\"mt-2\" id=\"nodes-table-wrap\">{7}</div>",
    "<a class=\"back-link\" href=\"#/nodes\">→ بازگشت به نودها</a>": "<a class=\"back-link\" href=\"#/nodes\">← Back to nodes</a>",
    "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>نود پیدا نشد</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/nodes\">بازگشت به فهرست نودها</a>\n        </div></div>": "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>Node not found</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/nodes\">Back to node list</a>\n        </div></div>",
    "در حال دریافت اطلاعات نود…": "Loading node details…",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\">{1} ری‌استارت</button>\n            <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{2}\">{3} توقف</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\">{1} Restart</button>\n            <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{2}\">{3} Stop</button>",
    "<button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\">{1} روشن‌کردن</button>": "<button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\">{1} Start</button>",
    "<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-logs\" data-node-id=\"{0}\">{1} لاگ‌ها</button>": "<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-logs\" data-node-id=\"{0}\">{1} Logs</button>",
    "<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n            <span class=\"pill pill-muted\">{3}</span>\n          </div>\n          <div class=\"sub\">سرور میزبان: <a href=\"#/servers/{4}\" style=\"color:var(--blue)\">{5}</a> · کلید نود: <span class=\"mono\">{6}</span></div>\n        </div>\n        <div class=\"detail-actions\">\n          {7}\n          {8}\n          {9}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-limits\" data-node-id=\"{10}\">{11} محدودیت‌ها</button>\n          {12}\n        </div>\n      </div>": "<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n            <span class=\"pill pill-muted\">{3}</span>\n          </div>\n          <div class=\"sub\">Host server: <a href=\"#/servers/{4}\" style=\"color:var(--blue)\">{5}</a> · Node key: <span class=\"mono\">{6}</span></div>\n        </div>\n        <div class=\"detail-actions\">\n          {7}\n          {8}\n          {9}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-limits\" data-node-id=\"{10}\">{11} Limits</button>\n          {12}\n        </div>\n      </div>",
    "<div class=\"banner {0}\"><span class=\"b-ico\">!</span><div>سرور میزبان این نود در حال حاضر آنلاین نیست ({1}). وضعیت نمایش‌داده‌شده مربوط به آخرین ارتباط است و کنترل نود، دریافت لاگ و اعمال تغییرات محدودیت تا اتصال مجدد ایجنت در دسترس نیست.</div></div>": "<div class=\"banner {0}\"><span class=\"b-ico\">!</span><div>The host server for this node is currently offline ({1}). The displayed status is from the last connection; node control, logs and limit changes are unavailable until the agent reconnects.</div></div>",
    " از صفحه سرور «اسکن مجدد نودها» را اجرا کنید.": " Run “Scan nodes again” from the server page.",
    "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>این نود در آخرین اسکن روی سرور پیدا نشد؛ ممکن است سرویس یا کانتینر آن حذف یا تغییر نام داده باشد. تا شناسایی مجدد، کنترل سرویس و دریافت لاگ در دسترس نیست.{0}</div></div>": "<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>This node was not found on the server during the last scan; its service or container may have been removed or renamed. Service control and logs are unavailable until it is discovered again.{0}</div></div>",
    "Xray API (آمار user>>>)": "Xray API (user>>> stats)",
    "کارت شبکه سرور (تقریبی)": "Server network interface (approximate)",
    "<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>داده ترافیک از ایجنت دریافت نشده است. اگر نود هنوز اجرا نشده یا API آمار Xray در دسترس نباشد، سنجش ترافیک ممکن نیست.</div></div>": "<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>Traffic data has not been received from the agent. If the node is not running yet or the Xray stats API is unavailable, traffic cannot be measured.</div></div>",
    "باقیمانده: {0}": "Remaining: {0}",
    "سقف تکمیل شده است": "Cap reached",
    "<div class=\"flex-between\" style=\"align-items:flex-end;gap:12px;flex-wrap:wrap\">\n          <div>\n            <div class=\"muted text-sm\">ترافیک مصرفی از سقف تعیین‌شده</div>\n            <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0} <small class=\"muted\" style=\"font-size:13px;font-weight:500\">/ {1}</small></div>\n          </div>\n          <div class=\"text-sm\" style=\"text-align:end\">\n            <div>{2} از سقف</div>\n            <div class=\"muted\">{3}</div>\n          </div>\n        </div>\n        <div class=\"mt-1\">{4}</div>": "<div class=\"flex-between\" style=\"align-items:flex-end;gap:12px;flex-wrap:wrap\">\n          <div>\n            <div class=\"muted text-sm\">Traffic used of the configured cap</div>\n            <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0} <small class=\"muted\" style=\"font-size:13px;font-weight:500\">/ {1}</small></div>\n          </div>\n          <div class=\"text-sm\" style=\"text-align:end\">\n            <div>{2} of cap</div>\n            <div class=\"muted\">{3}</div>\n          </div>\n        </div>\n        <div class=\"mt-1\">{4}</div>",
    "<div>\n          <div class=\"muted text-sm\">ترافیک مصرفی (بدون سقف تعیین‌شده)</div>\n          <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0}</div>\n        </div>": "<div>\n          <div class=\"muted text-sm\">Traffic used (no cap configured)</div>\n          <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0}</div>\n        </div>",
    "آخرین به‌روزرسانی ترافیک: {0}": "Last traffic update: {0}",
    "هنوز داده ترافیکی دریافت نشده": "No traffic data received yet",
    "وضعیت محدودیت": "Limit status",
    "{0} <span class=\"muted mono\">({1} بایت)</span>": "{0} <span class=\"muted mono\">({1} bytes)</span>",
    "<span class=\"muted\">بدون سقف</span>": "<span class=\"muted\">No cap</span>",
    "منبع سنجش ترافیک": "Traffic measurement source",
    "محدودیت زمانی (انقضا)": "Time limit (expiry)",
    "<span class=\"muted\">بدون محدودیت زمانی</span>": "<span class=\"muted\">No time limit</span>",
    "اعمال خودکار محدودیت": "Auto-enforce limits",
    "روشن": "On",
    "<span class=\"muted\">خاموش</span>": "<span class=\"muted\">Off</span>",
    "وضعیت محاسبه محدودیت": "Limit evaluation status",
    "شمارنده کل ایجنت": "Agent total counter",
    "مبنای محاسبه مصرف": "Usage baseline",
    "آخرین داده ترافیک": "Last traffic data",
    "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} ترافیک و محدودیت‌ها</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n        <div class=\"divider\"></div>\n        <div class=\"kv\">\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n        <div class=\"flex mt-2\" style=\"flex-wrap:wrap\">\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-node-limits\" data-node-id=\"{13}\">{14} ویرایش محدودیت‌ها</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"reset-traffic\" data-node-id=\"{15}\">{16} ریست شمارنده ترافیک</button>\n        </div>\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} Traffic &amp; limits</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n        <div class=\"divider\"></div>\n        <div class=\"kv\">\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n        <div class=\"flex mt-2\" style=\"flex-wrap:wrap\">\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-node-limits\" data-node-id=\"{13}\">{14} Edit limits</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"reset-traffic\" data-node-id=\"{15}\">{16} Reset traffic counter</button>\n        </div>\n      </div>",
    "{0} <small>از یک هسته</small>": "{0} <small>of one core</small>",
    "<span>معادل {0} از کل سرور</span>": "<span>Equivalent to {0} of the whole server</span>",
    "<span>{0} هسته سرور</span>{1}": "<span>{0} server cores</span>{1}",
    "<span>{0} از سقف حافظه</span>": "<span>{0} of the memory limit</span>",
    "<span>بدون سقف حافظه تعیین‌شده</span>": "<span>No memory limit configured</span>",
    "پروسه‌ها (PIDs)": "Processes (PIDs)",
    "{0} <small>پروسه</small>": "{0} <small>processes</small>",
    "دیسک نود": "Node disk",
    "{0} <small>حجم داده روی دیسک</small>": "{0} <small>data size on disk</small>",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} منابع نود</h2><span class=\"hint\">مصرف لحظه‌ای سرویس یا کانتینر نود</span></div>\n        <div class=\"res-grid\">{1}</div>\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Node resources</h2><span class=\"hint\">Live usage of the node service or container</span></div>\n        <div class=\"res-grid\">{1}</div>\n      </div>",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} تاریخچه نود</h2>{1}</div>\n        {2}\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Node history</h2>{1}</div>\n        {2}\n      </div>",
    "کانتینر داکر": "Docker container",
    "باینری systemd": "systemd binary",
    "نوع نود": "Node type",
    "کلید نود (node_key)": "Node key (node_key)",
    "نام اصلی": "Original name",
    "نام نمایشی (alias)": "Display name (alias)",
    "حالت استقرار": "Deployment mode",
    "نام سرویس systemd": "systemd service name",
    "نام کانتینر": "Container name",
    "پوشه برنامه": "Application directory",
    "پوشه داده": "Data directory",
    "پورت سرویس": "Service port",
    "پورت API": "API port",
    "نسخه": "Version",
    "نسخه Xray": "Xray version",
    "سرور میزبان": "Host server",
    "شناسه نود": "Node ID",
    "اولین مشاهده": "First seen",
    "آخرین مشاهده": "Last seen",
    "آخرین وضعیت شناسایی": "Last discovery status",
    "پیدا شد": "Found",
    "<span style=\"color:#ffb4b4\">پیدا نشد</span>": "<span style=\"color:#ffb4b4\">Not found</span>",
    "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} مشخصات نود</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n          {13}\n          {14}\n          {15}\n          {16}\n          {17}\n          {18}\n        </div>\n      </div>": "<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} Node specifications</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n          {13}\n          {14}\n          {15}\n          {16}\n          {17}\n          {18}\n        </div>\n      </div>",
    "در حال دریافت گزارش فعالیت…": "Loading activity log…",
    "{0} رویداد</span>": "{0} events</span>",
    "<div class=\"section-head\">\n        <h2>{0} رویدادهای اخیر پنل <span class=\"sub\">{1}</h2>\n        <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\">{2} بروزرسانی</button>\n      </div>": "<div class=\"section-head\">\n        <h2>{0} Recent panel events <span class=\"sub\">{1}</h2>\n        <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\">{2} Refresh</button>\n      </div>",
    "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🗒️</div><h3>هنوز رویدادی ثبت نشده است</h3>\n          <p>ورودها، تغییرات محدودیت نودها، دستورات و ویرایش سرورها در این بخش ثبت می‌شوند.</p>\n        </div></div>": "{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🗒️</div><h3>No events recorded yet</h3>\n          <p>Sign-ins, node limit changes, commands and server edits are recorded here.</p>\n        </div></div>",
    "رویداد": "Event",
    "در حال دریافت تنظیمات پنل…": "Loading panel settings…",
    "<li>ارتباط ایجنت‌ها با پنل و ورود شما به پنل از طریق HTTP انجام می‌شود؛ توکن نصب و داده‌ها روی بستر شبکه منتقل می‌شوند. توصیه می‌شود پنل را پشت یک پروکسی معکوس با HTTPS (مثل Caddy یا Nginx) قرار دهید، آدرس عمومی را با <span class=\"mono\">https://</span> وارد کنید و پورت خود پنل را مستقیماً روی اینترنت باز نگذارید.</li>": "<li>Agent-to-panel communication and your panel sign-in use HTTP; install tokens and data travel over the network. It is recommended to place the panel behind an HTTPS reverse proxy (such as Caddy or Nginx), enter a public address starting with <span class=\"mono\">https://</span>, and not expose the panel port directly to the internet.</li>",
    "<li>اگر پنل گواهی TLS معتبر دارد، در زمان ساخت دستور نصب گزینه «گواهی TLS پنل معتبر نیست» را فعال نکنید تا از <span class=\"mono\">-k</span> و <span class=\"mono\">--insecure</span> استفاده نشود.</li>": "<li>If the panel has a valid TLS certificate, do not enable “The panel does not have a valid TLS certificate” when generating the install command, so <span class=\"mono\">-k</span> and <span class=\"mono\">--insecure</span> are not used.</li>",
    "<li>توکن نصب یک‌بارمصرف است و با اولین اتصال موفق ایجنت باطل می‌شود. با «توکن نصب جدید» در صفحه سرور، توکن قبلی باطل و اتصال ایجنت فعلی قطع می‌شود و باید دستور نصب جدید را روی سرور اجرا کنید.</li>": "<li>The install token is single-use and is invalidated on the agent's first successful connection. Using “New install token” on the server page invalidates the previous token and disconnects the current agent; you must then run the new install command on the server.</li>",
    "<li>تمام داده‌های پنل (سرورها، نودها، تنظیمات محدودیت، تاریخچه و گزارش فعالیت) در یک فایل SQLite در مسیر <span class=\"mono\">/var/lib/nodeguard/nodeguard.db</span> نگهداری می‌شود. برای پشتیبان‌گیری امن (حتی هنگام اجرای سرویس) این دستور را روی سرور پنل اجرا کنید:\n        <div class=\"code-wrap mt-1\"><pre class=\"code-block\">sqlite3 /var/lib/nodeguard/nodeguard.db \".backup '/root/nodeguard-backup.db'\"</pre></div></li>": "<li>All panel data (servers, nodes, limit settings, history and activity log) is stored in a single SQLite file at <span class=\"mono\">/var/lib/nodeguard/nodeguard.db</span>. For a safe backup (even while the service is running), run this command on the panel server:\n        <div class=\"code-wrap mt-1\"><pre class=\"code-block\">sqlite3 /var/lib/nodeguard/nodeguard.db \".backup '/root/nodeguard-backup.db'\"</pre></div></li>",
    "<li>پس از به‌روزرسانی کد پنل در <span class=\"mono\">/opt/nodeguard</span>، سرویس را با <span class=\"mono\">systemctl restart nodeguard-panel</span> دوباره راه‌اندازی کنید. برای به‌روزرسانی ایجنت‌ها از دکمه «به‌روزرسانی ایجنت» در صفحه هر سرور استفاده کنید.</li>": "<li>After updating the panel code in <span class=\"mono\">/opt/nodeguard</span>, restart the service with <span class=\"mono\">systemctl restart nodeguard-panel</span>. To update agents, use the “Update agent” button on each server page.</li>",
    " · کاربر: {0}": " · User: {0}",
    "<div class=\"detail-head\">\n        <div>\n          <div class=\"title-row\"><h1>تنظیمات پنل</h1></div>\n          <div class=\"sub\">نسخه پنل: <span class=\"mono\">{0}</span>{1}</div>\n        </div>\n      </div>\n      <div class=\"grid grid-2\" style=\"align-items:start\">\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{2} تنظیمات عمومی</h2></div>\n          <form data-form=\"settings\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"set-public-url\">آدرس عمومی پنل (اختیاری)</label>\n              <input id=\"set-public-url\" name=\"public_url\" type=\"url\" dir=\"ltr\" value=\"{3}\" placeholder=\"{4}\" autocomplete=\"off\">\n              <span class=\"help\">در ساخت دستور نصب ایجنت استفاده می‌شود. اگر خالی باشد، آدرس فعلی مرورگر (<span class=\"mono\">{5}</span>) مبنا قرار می‌گیرد. اگر پنل پشت دامنه یا پروکسی HTTPS است، آدرس کامل مثل <span class=\"mono\">https://panel.example.com</span> را وارد کنید.</span>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"set-retention\">مدت نگهداری تاریخچه (روز)</label>\n                <input id=\"set-retention\" name=\"retention_days\" type=\"number\" min=\"1\" max=\"90\" step=\"1\" value=\"{6}\" dir=\"ltr\">\n                <span class=\"help\">نمونه‌های منابع سرور و ترافیک نودها چند روز نگه داشته شوند (۱ تا ۹۰).</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-push\">بازه ارسال ایجنت (ثانیه)</label>\n                <input id=\"set-push\" name=\"push_interval\" type=\"number\" min=\"2\" max=\"60\" step=\"1\" value=\"{7}\" dir=\"ltr\">\n                <span class=\"help\">فاصله پیش‌فرض heartbeat ایجنت‌ها (۲ تا ۶۰ ثانیه). از اتصال بعدی ایجنت‌ها اعمال می‌شود.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-sample\">بازه نمونه‌برداری ترافیک (ثانیه)</label>\n                <input id=\"set-sample\" name=\"sample_interval\" type=\"number\" min=\"1\" max=\"10\" step=\"0.5\" value=\"{8}\" dir=\"ltr\">\n                <span class=\"help\">هر چند ثانیه یک‌بار شمارنده ترافیک Xray نودها خوانده شود (۱ تا ۱۰ ثانیه). مقدار بیشتر فشار روی نودها را کم می‌کند و چون شمارنده‌ها تجمعی‌اند، مجموع ترافیک دقیق می‌ماند.</span>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">ذخیره تنظیمات</button>\n            </div>\n          </form>\n        </div>\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{9} تغییر رمز عبور</h2></div>\n          <form data-form=\"change-password\" novalidate autocomplete=\"off\">\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"pw-current\">رمز عبور فعلی</label>\n              <input id=\"pw-current\" name=\"current_password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" required>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"pw-new\">رمز عبور جدید</label>\n                <input id=\"pw-new\" name=\"new_password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n                <span class=\"help\">حداقل ۸ کاراکتر.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"pw-new2\">تکرار رمز عبور جدید</label>\n                <input id=\"pw-new2\" name=\"new_password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">تغییر رمز عبور</button>\n            </div>\n          </form>\n        </div>\n      </div>\n      <div class=\"card\" style=\"margin-top:14px\">\n        <div class=\"card-title\"><h2>{10} نکات امنیتی و پشتیبان‌گیری</h2></div>\n        <ul class=\"concept-list\" style=\"margin-top:0\">{11}</ul>\n      </div>": "<div class=\"detail-head\">\n        <div>\n          <div class=\"title-row\"><h1>Panel settings</h1></div>\n          <div class=\"sub\">Panel version: <span class=\"mono\">{0}</span>{1}</div>\n        </div>\n      </div>\n      <div class=\"grid grid-2\" style=\"align-items:start\">\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{2} General settings</h2></div>\n          <form data-form=\"settings\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"set-public-url\">Public panel URL (optional)</label>\n              <input id=\"set-public-url\" name=\"public_url\" type=\"url\" dir=\"ltr\" value=\"{3}\" placeholder=\"{4}\" autocomplete=\"off\">\n              <span class=\"help\">Used to generate the agent install command. If empty, the current browser URL (<span class=\"mono\">{5}</span>) is used. If the panel is behind a domain or HTTPS proxy, enter the full URL such as <span class=\"mono\">https://panel.example.com</span>.</span>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"set-retention\">History retention (days)</label>\n                <input id=\"set-retention\" name=\"retention_days\" type=\"number\" min=\"1\" max=\"90\" step=\"1\" value=\"{6}\" dir=\"ltr\">\n                <span class=\"help\">How many days server resource samples and node traffic are kept (1 to 90).</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-push\">Agent push interval (seconds)</label>\n                <input id=\"set-push\" name=\"push_interval\" type=\"number\" min=\"2\" max=\"60\" step=\"1\" value=\"{7}\" dir=\"ltr\">\n                <span class=\"help\">Default heartbeat interval for agents (2 to 60 seconds). Applied from the agents' next connection.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-sample\">Traffic sampling interval (seconds)</label>\n                <input id=\"set-sample\" name=\"sample_interval\" type=\"number\" min=\"1\" max=\"10\" step=\"0.5\" value=\"{8}\" dir=\"ltr\">\n                <span class=\"help\">How often node Xray traffic counters are read (1 to 10 seconds). A larger value reduces load on nodes, and because counters are cumulative, total traffic stays accurate.</span>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">Save settings</button>\n            </div>\n          </form>\n        </div>\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{9} Change password</h2></div>\n          <form data-form=\"change-password\" novalidate autocomplete=\"off\">\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"pw-current\">Current password</label>\n              <input id=\"pw-current\" name=\"current_password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" required>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"pw-new\">New password</label>\n                <input id=\"pw-new\" name=\"new_password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n                <span class=\"help\">At least 8 characters.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"pw-new2\">Repeat new password</label>\n                <input id=\"pw-new2\" name=\"new_password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">Change password</button>\n            </div>\n          </form>\n        </div>\n      </div>\n      <div class=\"card\" style=\"margin-top:14px\">\n        <div class=\"card-title\"><h2>{10} Security and backup tips</h2></div>\n        <ul class=\"concept-list\" style=\"margin-top:0\">{11}</ul>\n      </div>",
    "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🧭</div>\n        <h3>صفحه پیدا نشد</h3>\n        <p>آدرس درخواستی در پنل وجود ندارد یا حذف شده است.</p>\n        <a class=\"btn btn-primary\" href=\"#/\">بازگشت به داشبورد</a>\n      </div></div>": "<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🧭</div>\n        <h3>Page not found</h3>\n        <p>The requested address does not exist in the panel or has been removed.</p>\n        <a class=\"btn btn-primary\" href=\"#/\">Back to dashboard</a>\n      </div></div>",
    "ابتدا وارد شوید.": "Please sign in first.",
    "درخواست نامعتبر است.": "Invalid request.",
    "تلاش‌های ناموفق زیاد بود؛ چند دقیقه دیگر امتحان کنید.": "Too many failed attempts; try again in a few minutes.",
    "نام کاربری باید ۳ تا ۶۴ کاراکتر و شامل حروف انگلیسی، عدد و . _ - @ باشد.": "Username must be 3 to 64 characters and may contain English letters, digits, and . _ - @.",
    "رمز عبور طولانی‌تر از حد مجاز است.": "Password is too long.",
    "رمز عبور اشتباه است.": "Incorrect password.",
    "رمز عبور فعلی اشتباه است.": "Current password is incorrect.",
    "سرور پیدا نشد.": "Server not found.",
    "نود پیدا نشد.": "Node not found.",
    "سرور آفلاین است یا هنوز ایجنت آن متصل نشده است.": "The server is offline or its agent has not connected yet.",
    "نام سرور حداکثر ۸۰ کاراکتر باشد.": "Server name must be at most 80 characters.",
    "دستور خالی است.": "Command is empty.",
    "دستور طولانی است (حداکثر ۴۰۰۰ کاراکتر).": "Command is too long (maximum 4000 characters).",
    "این نوع دستور از این مسیر پشتیبانی نمی‌شود؛ برای نودها از مسیر نود استفاده کنید.": "This command type is not supported on this route; use the node route for nodes.",
    "دستور پیدا نشد.": "Command not found.",
    "نام نمایشی حداکثر ۸۰ کاراکتر باشد.": "Display name must be at most 80 characters.",
    "سقف ترافیک نمی‌تواند منفی باشد.": "Traffic cap cannot be negative.",
    "زمان انقضا نامعتبر است.": "Invalid expiry time.",
    "هیچ تغییری ارسال نشد.": "No changes were sent.",
    "عملیات نامعتبر است.": "Invalid operation.",
    "این نود روی سرور پیدا نشد.": "This node was not found on the server.",
    "مدت نگهداری تاریخچه بین ۱ تا ۹۰ روز است.": "History retention is between 1 and 90 days.",
    "بازه ارسال ایجنت بین ۲ تا ۶۰ ثانیه است.": "Agent push interval is between 2 and 60 seconds.",
    "بازه نمونه‌برداری ترافیک بین ۱ تا ۱۰ ثانیه است.": "Traffic sampling interval is between 1 and 10 seconds.",
    "آدرس عمومی پنل باید با http:// یا https:// کامل باشد.": "The public panel URL must be complete and start with http:// or https://.",
    "توکن ایجنت نامعتبر است.": "Invalid agent token.",
    "توکن نصب نامعتبر یا منقضی شده است؛ از پنل توکن جدید بگیرید.": "The install token is invalid or expired; get a new token from the panel.",
    "این توکن نصب قبلاً استفاده شده است.": "This install token has already been used.",
    "فایل نصب ایجنت پیدا نشد.": "Agent install file not found.",
    "فایل ایجنت پیدا نشد.": "Agent file not found.",
    "خطای داخلی سرور؛ لاگ پنل را بررسی کنید.": "Internal server error; check the panel logs.",
    "فایل‌های رابط کاربری نصب نشده‌اند.": "UI files are not installed.",
    "مهلت اجرای دستور تمام شد": "Command execution timed out",
    "ایجنت پاسخی برنگرداند": "The agent did not return a response",
    "پنل قبلاً راه‌اندازی شده است؛ لطفاً وارد شوید.": "The panel has already been set up; please sign in.",
    "توکن راه‌اندازی نامعتبر است؛ توکن را از خروجی اسکریپت نصب یا دستور nodeguard-setup-token کپی کنید.": "The setup token is invalid; copy it from the installer output or the nodeguard-setup-token command.",
    "توکن راه‌اندازی منقضی شده است؛ روی سرور دستور «sudo nodeguard-setup-token» را اجرا کنید تا توکن جدید (۱۵ دقیقه‌ای) بگیرید.": "The setup token has expired; run “sudo nodeguard-setup-token” on the server to get a new token (valid for 15 minutes).",
    "توقف این نود": "Stop node",
    "ری‌استارت این نود": "Restart node",
    "حذف نود": "Delete node",
    "حذف نود از سرور": "Node deleted",
    "حذف این نود در حال انجام است.": "Deletion of this node is already in progress.",
    "اطلاعات نود برای حذف معتبر نیست.": "Node deletion details are invalid.",
    "منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد.": "This node's resources are shared with another node; deletion was not performed.",
    "سرویس systemd این نود متوقف نشد؛ حذف انجام نشد.": "The node's systemd service could not be stopped; deletion was not performed.",
    "نود «{0}» به‌طور کامل از روی سرور حذف می‌شود: سرویس systemd یا کانتینر داکر، پوشه برنامه و پوشه داده آن پاک می‌شوند و ردیف نود از پنل حذف خواهد شد.<br><br><span class=\"muted\">این عملیات برگشت‌پذیر نیست و فقط وقتی نود روی سرور آنلاین باشد انجام می‌شود.</span>": "Node “{0}” will be completely removed from its server: its systemd service or Docker container, application directory and data directory will be deleted, and the node row will be removed from the panel.<br><br><span class=\"muted\">This operation is irreversible and is only possible while the node's server is online.</span>",
    "درخواست حذف نود «{0}» ارسال شد؛ در انتظار پاسخ ایجنت…": "Delete request for node “{0}” was sent; waiting for the agent response…",
    "نود «{0}» حذف شد.": "Node “{0}” was deleted.",
    "حذف نود «{0}» ناموفق بود: {1}": "Deleting node “{0}” failed: {1}",
    "{0} نود #one": "{0} node",
    "{0} نود محدودشده #one": "{0} limited node",
    "{0} نود پیدا نشد #one": "{0} node not found",
    "{0} سرور آفلاین #one": "{0} server offline",
    "{0} سرور در انتظار اتصال #one": "{0} server awaiting connection",
    " <small>· {0} هسته</small> #one": " <small>· {0} core</small>",
    "{0} سرور · {1} آنلاین #one": "{0} server · {1} online",
    "<div class=\"muted text-sm mt-1\">و {0} نود دیگر — <a href=\"#/nodes\" style=\"color:var(--blue)\">مشاهده همه نودها</a></div> #one": "<div class=\"muted text-sm mt-1\">and {0} more node — <a href=\"#/nodes\" style=\"color:var(--blue)\">View all nodes</a></div>",
    "<span>{0} هسته سرور</span>{1} #one": "<span>{0} server core</span>{1}",
    "{0} <small>پروسه</small> #one": "{0} <small>process</small>",
    "{0} رویداد</span> #one": "{0} event</span>",
    "{0} <span class=\"muted mono\">({1} بایت)</span> #one": "{0} <span class=\"muted mono\">({1} byte)</span>"
  };

  function fillTemplate(str, args) {
    if (!args.length) return str;
    return str.replace(/\{(\d+)\}/g, (match, idx) => {
      const i = Number(idx);
      return i < args.length && args[i] !== null && args[i] !== undefined ? String(args[i]) : match;
    });
  }

  function t(key, ...args) {
    const raw = String(key === null || key === undefined ? '' : key);
    let out = raw;
    if (LANG === 'en' && Object.prototype.hasOwnProperty.call(EN, raw)) out = EN[raw];
    return fillTemplate(out, args);
  }

  // Like t(), but picks the English singular catalog entry ("<key> #one") when count is 1.
  function tn(count, key, ...args) {
    const raw = String(key === null || key === undefined ? '' : key);
    const singular = `${raw} #one`;
    if (LANG === 'en' && Number(count) === 1 && Object.prototype.hasOwnProperty.call(EN, singular)) {
      return fillTemplate(EN[singular], args);
    }
    return t(raw, ...args);
  }

  /* i18n:raw-start */
  // Fixed messages emitted by the agent (and stored command errors) translated
  // on display so the agent itself stays language-neutral and lightweight.
  const OUTPUT_RULES_EN = [
    [/^خطای نامشخص$/, 'Unknown error'],
    [/^پاسخ نامعتبر از پنل دریافت شد$/, 'Invalid response from the panel'],
    [/^توکن نصب در تنظیمات ایجنت نیست؛ اسکریپت نصب را دوباره با --token اجرا کنید\.$/, 'Install token is missing from the agent config; run the install script again with --token.'],
    [/^پاسخ ثبت‌نام توکن ایجنت نداشت$/, 'The registration response did not contain an agent token'],
    [/^عملیات نامعتبر است\.$/, 'Invalid operation.'],
    [/^کانتینر داکر این نود پیدا نشد\.$/, 'Docker container for this node was not found.'],
    [/^سرویس systemd این نود پیدا نشد\.$/, 'systemd service for this node was not found.'],
    [/^systemctl روی سرور در دسترس نیست\.$/, 'systemctl is not available on the server.'],
    [/^نود «(.+)» روی این سرور پیدا نشد\.$/, 'Node “$1” was not found on this server.'],
    [/^حذف این نود در حال انجام است\.$/, 'Deletion of this node is already in progress.'],
    [/^اطلاعات نود برای حذف معتبر نیست\.$/, 'Node deletion details are invalid.'],
    [/^منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد\.$/, "This node's resources are shared with another node; deletion was not performed."],
    [/^سرویس systemd این نود متوقف نشد؛ حذف انجام نشد\.$/, "The node's systemd service could not be stopped; deletion was not performed."],
    [/^(سقف ترافیک|محدودیت زمانی) این نود فعال است؛ برای روشن‌کردن، ابتدا محدودیت را بردارید یا تمدید\/ریست کنید\.$/, (m, label) => `${label === 'سقف ترافیک' ? 'Traffic cap' : 'Time limit'} is active for this node; to start it, first remove the limit or extend/reset it.`],
    [/^نود از قبل در حال اجرا بود\.$/, 'Node was already running.'],
    [/^نود از قبل متوقف بود\.$/, 'Node was already stopped.'],
    [/^نود پیدا نشد\.$/, 'Node not found.'],
    [/^دریافت نسخه جدید ناموفق بود: (.*)$/s, 'Failed to fetch the new version: $1'],
    [/^فایل دریافتی معتبر نیست\.$/, 'The downloaded file is not valid.'],
    [/^ایجنت در آخرین نسخه است \((.+)\)\.$/, 'Agent is already at the latest version ($1).'],
    [/^نسخه جدید خطای نگارشی دارد: (.*)$/s, 'The new version has a syntax error: $1'],
    [/^نوشتن فایل ایجنت ناموفق بود: (.*)$/s, 'Failed to write the agent file: $1'],
    [/^ایجنت از (.+) به (.+) به‌روزرسانی شد؛ سرویس تا لحظاتی دیگر راه‌اندازی می‌شود\.$/, 'Agent updated from $1 to $2; the service will restart in a few moments.'],
    [/^دستور خالی است\.$/, 'Command is empty.'],
    [/^مهلت اجرای دستور \((\d+) ثانیه\) تمام شد\.$/, (m, sec) => `Command timed out (${sec} ${sec === '1' ? 'second' : 'seconds'}).`],
    [/^دستور پشتیبانی‌نشده: (.+)$/, 'Unsupported command: $1'],
    [/^مهلت اجرای دستور تمام شد$/, 'Command execution timed out'],
    [/^ایجنت پاسخی برنگرداند$/, 'The agent did not return a response'],
  ];
  /* i18n:raw-end */

  function localizeOutput(value) {
    const raw = value === null || value === undefined ? '' : String(value);
    if (LANG !== 'en' || !raw) return raw;
    let changed = false;
    const out = raw.split('\n').map((line) => {
      const trimmed = line.trim();
      if (!trimmed) return line;
      const indent = line.slice(0, line.indexOf(trimmed));
      if (Object.prototype.hasOwnProperty.call(EN, trimmed)) {
        changed = true;
        return indent + String(EN[trimmed]).replace(/\n/g, `\n${indent}`);
      }
      for (const [re, rep] of OUTPUT_RULES_EN) {
        if (re.test(trimmed)) {
          changed = true;
          return indent + trimmed.replace(re, rep);
        }
      }
      return line;
    });
    return changed ? out.join('\n') : raw;
  }

  function applyDocumentLang() {
    const html = document.documentElement;
    html.setAttribute('lang', LANG);
    html.setAttribute('dir', LANG === 'fa' ? 'rtl' : 'ltr');
  }

  function setLang(next) {
    const lang = next === 'en' ? 'en' : 'fa';
    if (lang !== LANG) {
      LANG = lang;
      try { window.localStorage.setItem('nodeguard.lang', LANG); } catch (err) { /* ignore */ }
    }
    applyDocumentLang();
    rerenderForLang();
  }

  function toggleLang() { setLang(LANG === 'fa' ? 'en' : 'fa'); }

  function langSwitchHtml() {
    const other = LANG === 'fa' ? 'en' : 'fa';
    const label = t("تغییر زبان");
    return `<button type="button" class="lang-btn" data-action="toggle-lang" title="${esc(label)}" aria-label="${esc(label)}">${esc(LANG_NAMES[other])}</button>`;
  }

  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
    nodes: '<path d="M12 3 3 7.5l9 4.5 9-4.5L12 3Z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/>',
    activity: '<path d="M3 12h4l2.5-7 5 14 2.5-7h4"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.08a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.08a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.55 1Z"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/>',
    terminal: '<path d="m4 17 6-6-6-6"/><path d="M12 19h8"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="m19 6-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
    key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.3-9.3M17 6l3 3M14 9l2 2"/>',
    play: '<path d="M7 4v16l13-8Z"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    restart: '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
    logs: '<path d="M4 6h16M4 10h16M4 14h10M4 18h7"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    shield: '<path d="M12 3 4.5 6v5.5c0 5 3.2 8.6 7.5 10 4.3-1.4 7.5-5 7.5-10V6Z"/>',
    upload: '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 20h16"/>',
    copy: '<rect x="9" y="9" width="10" height="10" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
  };

  function ico(name, size = 16) {
    return `<svg class="ico" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  }

  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (ch) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
    ));
  }

  function stripTags(html) {
    return String(html || '').replace(/<[^>]*>/g, ' ');
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // ------------------------------------------------------------------ //
  // Formatters
  // ------------------------------------------------------------------ //

  const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];

  function fmtBytes(bytes, digits) {
    if (bytes === null || bytes === undefined || Number.isNaN(Number(bytes))) return '—';
    let n = Math.max(0, Number(bytes));
    let i = 0;
    while (n >= 1024 && i < BYTE_UNITS.length - 1) { n /= 1024; i += 1; }
    const d = digits !== undefined ? digits : (i === 0 ? 0 : (n >= 100 ? 1 : 2));
    return `${n.toFixed(d).replace(/\.0+$/, '').replace(/(\.\d*[1-9])0+$/, '$1')} ${BYTE_UNITS[i]}`;
  }

  function fmtRate(bytesPerSec) { return `${fmtBytes(bytesPerSec || 0)}/s`; }

  function fmtNum(n, digits = 0) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
    return Number(n).toLocaleString('en-US', { maximumFractionDigits: digits });
  }

  function fmtPct(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
    return `${Number(n).toFixed(1).replace(/\.0$/, '')}%`;
  }

  function fmtDateTime(ts) {
    if (!ts) return '—';
    try {
      return new Date(Number(ts) * 1000).toLocaleString(LANG === 'en' ? 'en-US' : 'fa-IR', {
        year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
      });
    } catch (err) { return '—'; }
  }

  function fmtTime(ts) {
    try {
      return new Date(Number(ts) * 1000).toLocaleTimeString(LANG === 'en' ? 'en-US' : 'fa-IR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    } catch (err) { return '—'; }
  }

  function fmtClock(ts) {
    try {
      return new Date(Number(ts) * 1000).toLocaleTimeString(LANG === 'en' ? 'en-US' : 'fa-IR', { hour: '2-digit', minute: '2-digit' });
    } catch (err) { return '—'; }
  }

  function fmtAgo(ts) {
    if (!ts) return t("هرگز");
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - Number(ts)));
    if (diff < 8) return t("چند لحظه پیش");
    if (diff < 60) return t("{0} ثانیه پیش", diff);
    const m = Math.floor(diff / 60);
    if (m < 60) return t("{0} دقیقه پیش", m);
    const h = Math.floor(m / 60);
    if (h < 24) return t("{0} ساعت پیش", h);
    return t("{0} روز پیش", Math.floor(h / 24));
  }

  function fmtDuration(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d > 0) return t("{0} روز و {1} ساعت", d, h);
    if (h > 0) return t("{0} ساعت و {1} دقیقه", h, m);
    if (m > 0) return t("{0} دقیقه", m);
    return t("{0} ثانیه", s);
  }

  function fmtRemaining(sec) {
    if (sec === null || sec === undefined) return '—';
    if (Number(sec) <= 0) return t("منقضی شده ({0} پیش)", fmtDuration(-Number(sec)));
    return fmtDuration(sec);
  }

  function fmtExpiryShort(sec) {
    if (sec === null || sec === undefined) return '—';
    if (Number(sec) <= 0) return t("منقضی شده");
    if (sec < 3600) return t("{0} دقیقه", Math.ceil(sec / 60));
    if (sec < 86400) return t("{0} ساعت", Math.floor(sec / 3600));
    return t("{0} روز", Math.floor(sec / 86400));
  }

  function fmtUptime(sec) {
    if (sec === null || sec === undefined) return '—';
    const s = Math.max(0, Math.floor(Number(sec)));
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d > 0) return t("{0} روز {1} ساعت", d, h);
    if (h > 0) return t("{0} ساعت {1} دقیقه", h, m);
    return t("{0} دقیقه", m);
  }

  function barTone(pct) {
    if (pct === null || pct === undefined) return '';
    if (pct >= 90) return 'bad';
    if (pct >= 70) return 'warn';
    return 'ok';
  }

  function pctOf(used, total) {
    if (!total || used === null || used === undefined) return null;
    return Math.max(0, Math.min(100, (100 * Number(used)) / Number(total)));
  }

  // ------------------------------------------------------------------ //
  // Labels
  // ------------------------------------------------------------------ //

  function serverStatusInfo(status) {
    if (status === 'online') return { text: t("آنلاین"), tone: 'ok' };
    if (status === 'offline') return { text: t("آفلاین"), tone: 'bad' };
    if (status === 'pending') return { text: t("در انتظار اتصال"), tone: 'warn' };
    return { text: status || t("نامشخص"), tone: 'muted' };
  }

  function nodeStateInfo(node) {
    if (!node.present) return { text: t("پیدا نشد"), tone: 'bad' };
    if (node.auto_stopped) return { text: t("متوقف (محدودیت)"), tone: 'warn' };
    switch (node.state) {
      case 'running': return { text: t("در حال اجرا"), tone: 'ok' };
      case 'stopped': return { text: t("متوقف"), tone: 'muted' };
      case 'failed': return { text: t("خطا"), tone: 'bad' };
      case 'starting': return { text: t("در حال راه‌اندازی"), tone: 'info' };
      case 'stopping': return { text: t("در حال توقف"), tone: 'info' };
      case 'restarting': return { text: t("در حال ری‌استارت"), tone: 'info' };
      case 'unknown': return { text: t("نامشخص"), tone: 'muted' };
      default: return { text: node.state || t("نامشخص"), tone: 'muted' };
    }
  }

  function kindBadge(kind) {
    const label = kind === 'pasarguard' ? 'PasarGuard' : (kind === 'rebecca' ? 'Rebecca' : kind);
    return `<span class="kind kind-${esc(kind)}">${esc(label)}</span>`;
  }

  function pill(text, tone) {
    return `<span class="pill pill-${tone || 'muted'}"><i class="dot"></i>${esc(text)}</span>`;
  }

  function bar(pct, tone, thin) {
    const p = Math.max(0, Math.min(100, Number(pct) || 0));
    return `<div class="bar ${tone || ''} ${thin ? 'thin' : ''}"><span style="width:${p.toFixed(1)}%"></span></div>`;
  }

  function limitReasonLabel(reason) {
    if (reason === 'traffic') return t("سقف ترافیک");
    if (reason === 'time') return t("محدودیت زمانی");
    return t("محدودیت");
  }

  function stopReasonText(node) {
    if (!node.auto_stopped) return '';
    const reason = limitReasonLabel(node.stop_reason);
    if (node.stop_reason === 'traffic') return t("سقف ترافیک مجاز این نود پر شده و به‌صورت خودکار متوقف شده است. برای روشن شدن، سقف را افزایش دهید یا ترافیک را ریست کنید.");
    if (node.stop_reason === 'time') return t("زمان مجاز این نود به پایان رسیده و به‌صورت خودکار متوقف شده است. برای روشن شدن، تاریخ انقضا را تمدید کنید یا محدودیت زمانی را بردارید.");
    return t("این نود به‌دلیل {0} به‌صورت خودکار متوقف شده است.", reason);
  }

  /* i18n:raw-start */
  const ACTION_LABELS = {
    'login': 'ورود موفق',
    'login_failed': 'تلاش ناموفق ورود',
    'logout': 'خروج از حساب',
    'password.changed': 'تغییر رمز عبور',
    'setup.completed': 'راه‌اندازی اولیه پنل',
    'server.created': 'افزودن سرور',
    'server.updated': 'ویرایش سرور',
    'server.deleted': 'حذف سرور',
    'server.enrolled': 'اتصال ایجنت به سرور',
    'server.enroll_token': 'ساخت توکن نصب جدید',
    'node.settings': 'تغییر محدودیت نود',
    'node.traffic_reset': 'ریست ترافیک نود',
    'settings.updated': 'تغییر تنظیمات پنل',
    'command.cmd.exec': 'اجرای دستور شل',
    'command.discover': 'اسکن مجدد نودها',
    'command.agent.update': 'به‌روزرسانی ایجنت',
    'command.node.start': 'روشن‌کردن نود',
    'command.node.stop': 'توقف نود',
    'command.node.restart': 'ری‌استارت نود',
    'command.node.logs': 'مشاهده لاگ نود',
    'command.node.delete': 'حذف نود از سرور',
    'node.deleted': 'حذف نود از سرور',
  };
  /* i18n:raw-end */

  // ------------------------------------------------------------------ //
  // Charts (inline SVG)
  // ------------------------------------------------------------------ //

  function niceMax(value) {
    if (!Number.isFinite(value) || value <= 0) return 1;
    const exp = Math.pow(10, Math.floor(Math.log10(value)));
    const f = value / exp;
    let nice;
    if (f <= 1) nice = 1;
    else if (f <= 2) nice = 2;
    else if (f <= 5) nice = 5;
    else nice = 10;
    return nice * exp;
  }

  /**
   * series: [{ label, color, points: [{t, v}] }]
   * opts: { height, yMax, format, area, suffix }
   */
  function buildChart(series, opts) {
    const o = Object.assign({ height: 190, yMax: null, format: (v) => fmtBytes(v), area: true }, opts || {});
    const W = 720;
    const H = o.height;
    const padL = 62, padR = 12, padT = 12, padB = 24;
    const clean = series.map((s) => ({
      label: s.label,
      color: s.color,
      points: (s.points || []).filter((p) => p && p.v !== null && p.v !== undefined && Number.isFinite(Number(p.v)))
        .map((p) => ({ t: Number(p.t), v: Math.max(0, Number(p.v)) })),
    }));
    const all = clean.flatMap((s) => s.points);
    if (!all.length) return t("<div class=\"chart-empty\">هنوز داده‌ای ثبت نشده است؛ پس از چند نمونه‌گیری نمودار نمایش داده می‌شود.</div>");
    const xMin = Math.min(...all.map((p) => p.t));
    const xMax = Math.max(...all.map((p) => p.t));
    let hi = o.yMax !== null && o.yMax !== undefined ? o.yMax : Math.max(...all.map((p) => p.v), 0);
    if (hi <= 0) hi = 1;
    hi = niceMax(hi);
    const lo = 0;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const sx = (t) => padL + (xMax === xMin ? plotW / 2 : ((t - xMin) / (xMax - xMin)) * plotW);
    const sy = (v) => padT + (1 - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo)) * plotH;

    let grid = '';
    const rows = 4;
    for (let i = 0; i <= rows; i += 1) {
      const val = lo + ((hi - lo) * i) / rows;
      const y = sy(val);
      grid += `<line class="grid-line" x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"/>`;
      grid += `<text class="axis-text" x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end">${esc(o.format(val))}</text>`;
    }
    let xLabels = '';
    const ticks = xMax === xMin ? [xMin] : [xMin, xMin + (xMax - xMin) / 2, xMax];
    ticks.forEach((t, idx) => {
      const anchor = idx === 0 ? 'start' : (idx === ticks.length - 1 ? 'end' : 'middle');
      const x = idx === 0 ? padL : (idx === ticks.length - 1 ? W - padR : sx(t));
      xLabels += `<text class="axis-text" x="${x.toFixed(1)}" y="${H - 6}" text-anchor="${anchor}">${esc(fmtClock(t))}</text>`;
    });

    const lines = clean.map((s, idx) => {
      if (!s.points.length) return '';
      const pts = s.points.map((p) => ({ x: sx(p.t), y: sy(p.v) }));
      const d = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
      let out = '';
      if (o.area && pts.length > 1) {
        const areaD = `${d} L${pts[pts.length - 1].x.toFixed(1)},${(H - padB).toFixed(1)} L${pts[0].x.toFixed(1)},${(H - padB).toFixed(1)} Z`;
        out += `<path class="series-area" d="${areaD}" fill="${s.color}"/>`;
      }
      out += `<path class="series-line" d="${d}" stroke="${s.color}"/>`;
      if (pts.length === 1) out += `<circle cx="${pts[0].x.toFixed(1)}" cy="${pts[0].y.toFixed(1)}" r="3" fill="${s.color}"/>`;
      return `<g data-series="${idx}">${out}</g>`;
    }).join('');

    const legend = clean.filter((s) => s.points.length).map((s) => (
      `<span class="lg"><i class="sw" style="background:${s.color}"></i>${esc(s.label)}</span>`
    )).join('');

    return t("<div class=\"chart-legend\">{0}</div>\n      <svg class=\"chart\" viewBox=\"0 0 {1} {2}\" role=\"img\" aria-label=\"نمودار تاریخی\">\n        {3}{4}{5}\n      </svg>", legend, W, H, grid, xLabels, lines);
  }

  // ------------------------------------------------------------------ //
  // API client
  // ------------------------------------------------------------------ //

  async function api(path, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    const init = { method, credentials: 'same-origin', headers };
    if (method !== 'GET' && method !== 'HEAD') headers['X-Requested-With'] = 'nodeguard';
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    let res;
    try {
      res = await fetch(`${BASE}/api${path}`, init);
    } catch (err) {
      const e = new Error(t(MSG.connectFailed));
      e.status = 0;
      e.rawDetail = MSG.connectFailed;
      throw e;
    }
    const text = await res.text();
    let data = null;
    if (text) { try { data = JSON.parse(text); } catch (err) { data = null; } }
    if (!res.ok) {
      let detail = data && data.detail;
      if (Array.isArray(detail)) {
        detail = detail.map((d) => (d && d.msg ? d.msg : JSON.stringify(d))).join(LANG === 'en' ? ', ' : t("؛ "));
      }
      if (!detail) detail = t("خطای سرور (کد {0})", res.status);
      const rawDetail = String(detail);
      const e = new Error(t(rawDetail));
      e.status = res.status;
      e.rawDetail = rawDetail;
      throw e;
    }
    return data;
  }

  // ------------------------------------------------------------------ //
  // Toasts
  // ------------------------------------------------------------------ //

  function toast(message, tone = 'info', timeout = 4200) {
    const root = document.getElementById('toasts');
    if (!root) return;
    const el = document.createElement('div');
    el.className = `toast ${tone}`;
    const mark = tone === 'ok' ? '✓' : (tone === 'bad' ? '✕' : (tone === 'warn' ? '!' : 'i'));
    el.innerHTML = `<span class="t-ico">${mark}</span><span>${esc(message)}</span>`;
    root.appendChild(el);
    setTimeout(() => { try { el.remove(); } catch (err) { /* ignore */ } }, timeout);
  }

  // ------------------------------------------------------------------ //
  // Modal system
  // ------------------------------------------------------------------ //

  function openModal(opts) {
    const { title, body, foot = '', size = '', onClose = null, closable = true } = opts;
    const root = document.getElementById('modal-root');
    const closeBtn = closable
      ? t("<button type=\"button\" class=\"modal-close\" data-action=\"close-modal\" aria-label=\"بستن\" title=\"بستن\">✕</button>")
      : '';
    root.innerHTML = `<div class="modal-backdrop">
        <div class="modal ${size}" role="dialog" aria-modal="true">
          <div class="modal-head"><h3>${title}</h3>${closeBtn}</div>
          <div class="modal-body">${body}</div>
          ${foot ? `<div class="modal-foot">${foot}</div>` : ''}
        </div>
      </div>`;
    state.modal = { onClose };
    state.modalOpen = true;
    const focusEl = root.querySelector('input:not([type=hidden]):not([type=checkbox]), select, textarea');
    if (focusEl) setTimeout(() => { try { focusEl.focus(); } catch (err) { /* ignore */ } }, 40);
  }

  function closeModal() {
    const root = document.getElementById('modal-root');
    if (!root) return;
    const current = state.modal;
    root.innerHTML = '';
    state.modalOpen = false;
    state.modal = null;
    if (current && typeof current.onClose === 'function') {
      try { current.onClose(); } catch (err) { /* ignore */ }
    }
  }

  function confirmDialog(opts) {
    const { title = t("تأیید عملیات"), message, confirmLabel = t("تأیید"), cancelLabel = t("انصراف"), danger = false, onConfirm } = opts;
    openModal({
      title: esc(title),
      body: `<div class="text-sm" style="color:var(--text-2);line-height:2">${message}</div>`,
      foot: `<button type="button" class="btn btn-ghost" data-action="close-modal">${esc(cancelLabel)}</button>
             <button type="button" class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-action="confirm-ok">${esc(confirmLabel)}</button>`,
      onClose: () => { if (state.confirmCallback) { state.confirmCallback = null; } },
    });
    state.confirmCallback = onConfirm;
  }

  // ------------------------------------------------------------------ //
  // Client state
  // ------------------------------------------------------------------ //

  const state = {
    user: null,
    me: null,
    setup: null,
    route: { name: 'dashboard', params: {}, key: 'dashboard:', raw: '/' },
    overview: null,
    serverDetail: null,
    nodeDetail: null,
    settings: null,
    audit: null,
    history: { server: null, node: null },
    historyRange: { server: 60, node: 60 },
    filters: { nodes: { q: '', server: '', kind: '', status: '' } },
    modalOpen: false,
    modal: null,
    confirmCallback: null,
    loading: false,
    refreshing: false,
    refreshQueued: false,
    loadError: '',
    detailError: '',
    connError: false,
    viewFormDirty: false,
    lastSync: 0,
    lastPollAt: 0,
    authScreen: '',
    loginNotice: '',
    setupInfo: null,
  };

  /* i18n:raw-start */
  const NAV_ITEMS = [
    { key: 'dashboard', label: 'داشبورد', icon: 'dashboard', href: '#/' },
    { key: 'servers', label: 'سرورها', icon: 'server', href: '#/servers', count: true },
    { key: 'nodes', label: 'نودها', icon: 'nodes', href: '#/nodes', count: true },
    { key: 'activity', label: 'فعالیت', icon: 'activity', href: '#/activity' },
    { key: 'settings', label: 'تنظیمات', icon: 'settings', href: '#/settings' },
  ];

  const ROUTE_META = {
    dashboard: { title: 'داشبورد', sub: 'نمای کلی سرورها، نودها و ترافیک' },
    servers: { title: 'سرورها', sub: 'مدیریت سرورهای متصل به پنل' },
    server: { title: 'جزئیات سرور', sub: '' },
    nodes: { title: 'نودها', sub: 'همه نودهای شناسایی‌شده روی سرورها' },
    node: { title: 'جزئیات نود', sub: '' },
    activity: { title: 'گزارش فعالیت', sub: 'رویدادهای اخیر پنل' },
    settings: { title: 'تنظیمات', sub: 'تنظیمات پنل و حساب کاربری' },
    notfound: { title: 'صفحه پیدا نشد', sub: '' },
  };

  const RANGE_OPTIONS = [
    { m: 15, label: '۱۵ دقیقه' },
    { m: 60, label: '۱ ساعت' },
    { m: 360, label: '۶ ساعت' },
    { m: 1440, label: '۲۴ ساعت' },
  ];
  /* i18n:raw-end */

  // ------------------------------------------------------------------ //
  // Routing / page title / navigation
  // ------------------------------------------------------------------ //

  function parseHash() {
    let raw = location.hash || '#/';
    if (raw.startsWith('#')) raw = raw.slice(1);
    if (!raw.startsWith('/')) raw = `/${raw}`;
    const parts = raw.split('/').filter((p) => p !== '').map((p) => {
      try { return decodeURIComponent(p); } catch (err) { return p; }
    });
    const route = { name: 'notfound', params: {}, key: '', raw };
    const head = (parts[0] || '').toLowerCase();
    if (head === '') {
      route.name = 'dashboard';
    } else if (head === 'servers') {
      if (parts.length === 1) route.name = 'servers';
      else if (parts.length === 2 && /^\d+$/.test(parts[1])) { route.name = 'server'; route.params.id = Number(parts[1]); }
    } else if (head === 'nodes') {
      if (parts.length === 1) route.name = 'nodes';
      else if (parts.length === 2 && /^\d+$/.test(parts[1])) { route.name = 'node'; route.params.id = Number(parts[1]); }
    } else if (head === 'activity' && parts.length === 1) {
      route.name = 'activity';
    } else if (head === 'settings' && parts.length === 1) {
      route.name = 'settings';
    }
    route.key = `${route.name}:${route.params.id !== undefined ? route.params.id : ''}`;
    return route;
  }

  function sameRoute(route) {
    return Boolean(route && state.route && route.key === state.route.key);
  }

  function goto(hash) {
    if (location.hash === hash) {
      if (state.user) navigate();
    } else {
      location.hash = hash;
    }
  }

  function setActiveNav(name) {
    const navName = name === 'server' ? 'servers' : (name === 'node' ? 'nodes' : name);
    document.querySelectorAll('[data-nav]').forEach((el) => {
      el.classList.toggle('active', el.getAttribute('data-nav') === navName);
    });
  }

  function updateTitles() {
    const route = state.route;
    const meta = ROUTE_META[route.name] || ROUTE_META.notfound;
    let title = t(meta.title);
    let sub = t(meta.sub);
    if (route.name === 'server' && state.serverDetail && state.serverDetail.server) {
      title = state.serverDetail.server.name;
      sub = t("جزئیات سرور #{0}", route.params.id);
    } else if (route.name === 'node' && state.nodeDetail && state.nodeDetail.node) {
      const n = state.nodeDetail.node;
      title = n.display_name || n.node_key;
      sub = t("جزئیات نود · {0}", (state.nodeDetail.server && state.nodeDetail.server.name) || '');
    }
    const titleEl = document.getElementById('page-title');
    const subEl = document.getElementById('page-sub');
    if (titleEl) titleEl.textContent = title;
    if (subEl) subEl.textContent = sub || '';
    document.title = `${title} | NodeGuard`;
  }

  function syncNavCounts() {
    const stats = state.overview ? state.overview.stats : null;
    const setCount = (key, value) => {
      document.querySelectorAll(`[data-count="${key}"]`).forEach((el) => {
        el.textContent = value === null || value === undefined ? '' : String(value);
      });
    };
    setCount('servers', stats ? stats.servers_total : null);
    setCount('nodes', stats ? stats.nodes_total : null);
  }

  // ------------------------------------------------------------------ //
  // Shell (sidebar + topbar + view container) and login screen
  // ------------------------------------------------------------------ //

  function renderShell() {
    state.authScreen = 'app';
    state.loginNotice = '';
    applyDocumentLang();
    const username = (state.user && state.user.username) || '';
    const initial = (username || '?').trim().charAt(0).toUpperCase();
    const navLinks = NAV_ITEMS.map((item) => (
      `<a href="${item.href}" data-nav="${item.key}">${ico(item.icon, 18)}<span>${esc(t(item.label))}</span>${item.count ? `<span class="count" data-count="${item.key}"></span>` : ''}</a>`
    )).join('');
    const bottomLinks = NAV_ITEMS.map((item) => (
      `<a href="${item.href}" data-nav="${item.key}">${ico(item.icon, 19)}<span>${esc(t(item.label))}</span></a>`
    )).join('');
    const app = document.getElementById('app');
    app.innerHTML = t("<div class=\"layout\">\n        <aside class=\"sidebar\">\n          <div class=\"brand\">\n            <img src=\"{0}/favicon.svg\" alt=\"\">\n            <div><div class=\"brand-name\">NodeGuard</div><span class=\"brand-sub\">پنل مدیریت نودها</span></div>\n          </div>\n          <nav class=\"nav\" aria-label=\"ناوبری اصلی\">{1}</nav>\n          <div class=\"sidebar-foot\">\n            <div class=\"user-chip\"><span class=\"avatar\">{2}</span><div style=\"min-width:0\"><div style=\"color:var(--text);overflow:hidden;text-overflow:ellipsis\">{3}</div><div class=\"text-sm muted\">مدیر پنل</div></div></div>\n            <button type=\"button\" class=\"btn btn-sm btn-ghost btn-block\" data-action=\"logout\">{4} خروج از حساب</button>\n          </div>\n        </aside>\n        <div class=\"main\">\n          <header class=\"topbar\">\n            <div style=\"min-width:0\"><h1 id=\"page-title\">داشبورد</h1><div class=\"sub\" id=\"page-sub\"></div></div>\n            <div class=\"topbar-tools\">\n              {5}\n              <div class=\"topbar-status\">\n                <span class=\"live-dot\" id=\"live-dot\"></span><span id=\"sync-text\">در حال همگام‌سازی…</span>\n                <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\" title=\"بروزرسانی\" aria-label=\"بروزرسانی\">{6}</button>\n              </div>\n            </div>\n          </header>\n          <main id=\"view\"></main>\n        </div>\n      </div>\n      <nav class=\"bottom-nav\" aria-label=\"ناوبری موبایل\">{7}</nav>", BASE, navLinks, esc(initial), esc(username), ico('logout', 15), langSwitchHtml(), ico('refresh', 15), bottomLinks);
  }

  function renderLogin(notice) {
    const app = document.getElementById('app');
    if (!app) return;
    state.authScreen = 'login';
    state.loginNotice = notice || '';
    state.setup = null;
    state.setupInfo = null;
    applyDocumentLang();
    document.title = t("ورود | NodeGuard");
    app.innerHTML = t("<div class=\"login-page\">\n        <div class=\"login-card\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>پنل مدیریت نودها</small></div>\n          </div>\n          <p class=\"lead\">برای مشاهده و کنترل سرورها و نودها، رمز عبور خود را وارد کنید.</p>\n          <form data-form=\"login\" novalidate>\n            <div class=\"form-error\" id=\"login-error\" role=\"alert\">{2}</div>\n            <div class=\"field\"><label for=\"login-pass\">رمز عبور</label>\n              <input id=\"login-pass\" name=\"password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" autofocus required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">ورود به پنل</button>\n          </form>\n        </div>\n      </div>", langSwitchHtml(), BASE, esc(state.loginNotice ? t(state.loginNotice) : ''));
    const p = document.getElementById('login-pass');
    if (p) { try { p.focus(); } catch (err) { /* ignore */ } }
  }

  function renderSetup(setup, keepTimer) {
    const app = document.getElementById('app');
    if (!app) return;
    state.authScreen = 'setup';
    state.setupInfo = setup || null;
    applyDocumentLang();
    document.title = t("راه‌اندازی اولیه | NodeGuard");
    const active = Boolean(setup && setup.token_active);
    const expiresIn = active
      ? Math.max(0, keepTimer
        ? ((state.setup && state.setup.tokenExpiresAt) ? state.setup.tokenExpiresAt - Date.now() / 1000 : 0)
        : Number(setup.token_expires_in) || 0)
      : 0;
    state.setup = active ? { tokenExpiresAt: Date.now() / 1000 + expiresIn } : null;
    app.innerHTML = t("<div class=\"login-page\">\n        <div class=\"login-card login-card-wide\">\n          <div class=\"auth-lang\">{0}</div>\n          <div class=\"login-brand\">\n            <img src=\"{1}/favicon.svg\" alt=\"\">\n            <div><h1>NodeGuard</h1><small>راه‌اندازی اولیه پنل مدیریت نودها</small></div>\n          </div>\n          <p class=\"lead\">پنل هنوز حساب مدیر ندارد. توکن راه‌اندازی را از خروجی اسکریپت نصب (یا فایل <code dir=\"ltr\">/root/nodeguard-setup-token.txt</code>) بردارید و رمز عبور دلخواه خود را تعریف کنید.</p>\n          <div class=\"setup-status {2}\" id=\"setup-token-status\">\n            {3}\n          </div>\n          <form data-form=\"setup\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\"><label for=\"setup-token\">توکن راه‌اندازی (یک‌بارمصرف، ۱۵ دقیقه اعتبار)</label>\n              <input id=\"setup-token\" name=\"token\" type=\"text\" autocomplete=\"off\" dir=\"ltr\" spellcheck=\"false\" placeholder=\"SETUP_TOKEN\" required></div>\n            <div class=\"field\"><label for=\"setup-password\">رمز عبور</label>\n              <input id=\"setup-password\" name=\"password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              <span class=\"help\">حداقل ۸ کاراکتر.</span></div>\n            <div class=\"field\"><label for=\"setup-password2\">تکرار رمز عبور</label>\n              <input id=\"setup-password2\" name=\"password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required></div>\n            <button type=\"submit\" class=\"btn btn-primary btn-block\" style=\"margin-top:6px\">ایجاد حساب مدیر و ورود به پنل</button>\n          </form>\n          <div class=\"login-foot\">پس از تعریف رمز عبور، این توکن باطل می‌شود و ورودهای بعدی فقط با رمز عبور شما انجام می‌شود.</div>\n        </div>\n      </div>", langSwitchHtml(), BASE, active ? 'ok' : 'warn', active
              ? t("توکن راه‌اندازی فعال است؛ اعتبار باقی‌مانده: <b id=\"setup-token-remaining\">{0}</b>", esc(fmtDuration(expiresIn)))
              : t("توکن راه‌اندازی فعالی وجود ندارد یا منقضی شده است. روی سرور دستور <code dir=\"ltr\">sudo nodeguard-setup-token</code> را اجرا کنید تا توکن جدید بگیرید، سپس صفحه را بازخوانی کنید."));
    const tokenInput = document.getElementById('setup-token');
    if (tokenInput) { try { tokenInput.focus(); } catch (err) { /* ignore */ } }
  }

  function sessionExpired() {
    state.user = null;
    state.me = null;
    state.setup = null;
    state.modalOpen = false;
    state.modal = null;
    state.confirmCallback = null;
    state.overview = null;
    state.serverDetail = null;
    state.nodeDetail = null;
    state.settings = null;
    state.audit = null;
    const root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
    renderLogin(MSG.sessionExpired);
  }

  function rerenderForLang() {
    const root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
    state.modalOpen = false;
    state.modal = null;
    state.confirmCallback = null;
    if (state.user) {
      renderShell();
      const navName = state.route.name === 'server' ? 'servers' : (state.route.name === 'node' ? 'nodes' : state.route.name);
      setActiveNav(navName);
      paint();
      updateSync();
      if (state.route.name !== 'notfound') refreshNow();
      return;
    }
    if (state.authScreen === 'setup') {
      const info = Object.assign({}, state.setupInfo || {}, {
        token_active: Boolean(state.setup && state.setup.tokenExpiresAt && state.setup.tokenExpiresAt > Date.now() / 1000),
      });
      renderSetup(info, true);
      return;
    }
    renderLogin(state.loginNotice || '');
  }

  // ------------------------------------------------------------------ //
  // Rendering entry point
  // ------------------------------------------------------------------ //

  function paint() {
    const view = document.getElementById('view');
    if (!view) return;
    const active = document.activeElement;
    const focusId = active && active.id && view.contains(active) ? active.id : null;
    let selStart = null;
    let selEnd = null;
    if (focusId && typeof active.selectionStart === 'number') {
      selStart = active.selectionStart;
      selEnd = active.selectionEnd;
    }
    view.innerHTML = renderView();
    updateTitles();
    syncNavCounts();
    if (focusId) {
      const el = document.getElementById(focusId);
      if (el) {
        try {
          el.focus({ preventScroll: true });
          if (selStart !== null && el.setSelectionRange) el.setSelectionRange(selStart, selEnd);
        } catch (err) { /* ignore */ }
      }
    }
  }

  // ------------------------------------------------------------------ //
  // Data loading / polling
  // ------------------------------------------------------------------ //

  async function loadRouteData(initial, route) {
    if (route.name === 'dashboard' || route.name === 'servers' || route.name === 'nodes') {
      const data = await api('/overview');
      if (sameRoute(route)) state.overview = data;
      return;
    }
    if (route.name === 'server') {
      const id = route.params.id;
      const range = state.historyRange.server;
      const [o, d, h] = await Promise.all([
        api('/overview'),
        api(`/servers/${id}`),
        api(`/servers/${id}/history?minutes=${range}`),
      ]);
      if (!sameRoute(route)) return;
      state.overview = o;
      state.serverDetail = d;
      state.history.server = { range, points: (h && h.points) || [] };
      return;
    }
    if (route.name === 'node') {
      const id = route.params.id;
      const range = state.historyRange.node;
      const [o, d, h] = await Promise.all([
        api('/overview'),
        api(`/nodes/${id}`),
        api(`/nodes/${id}/history?minutes=${range}`),
      ]);
      if (!sameRoute(route)) return;
      state.overview = o;
      state.nodeDetail = d;
      state.history.node = { range, points: (h && h.points) || [] };
      return;
    }
    if (route.name === 'activity') {
      const [o, a] = await Promise.all([api('/overview'), api('/audit?limit=200')]);
      if (!sameRoute(route)) return;
      state.overview = o;
      state.audit = (a && a.entries) || [];
      return;
    }
    if (route.name === 'settings') {
      const o = await api('/overview');
      if (!sameRoute(route)) return;
      state.overview = o;
      if (initial || !state.settings) {
        const s = await api('/settings');
        if (!sameRoute(route)) return;
        state.settings = s;
      }
      return;
    }
    const o = await api('/overview');
    if (sameRoute(route)) state.overview = o;
  }

  async function runRefresh(initial) {
    const route = state.route;
    if (state.refreshing) {
      if (initial) state.refreshQueued = true;
      return;
    }
    state.refreshing = true;
    if (initial) state.loading = true;
    try {
      await loadRouteData(initial, route);
      if (!sameRoute(route)) return;
      state.connError = false;
      state.lastSync = Date.now();
      state.loading = false;
      state.loadError = '';
      if (initial) state.detailError = '';
      if (!state.modalOpen && !state.viewFormDirty) paint();
      else { updateTitles(); syncNavCounts(); }
    } catch (err) {
      if (err && err.status === 401) { sessionExpired(); return; }
      if (!sameRoute(route)) return;
      if (initial) {
        state.loading = false;
        if ((route.name === 'server' || route.name === 'node') && err && err.status === 404) {
          state.detailError = err.message || t("مورد درخواستی پیدا نشد.");
        } else {
          state.loadError = (err && err.message) || t("خطا در دریافت اطلاعات از پنل.");
        }
        if (!state.modalOpen) paint();
      } else if ((route.name === 'server' || route.name === 'node') && err && (err.status === 404 || err.status === 422)) {
        state.detailError = err.message || t("مورد درخواستی پیدا نشد.");
        state.serverDetail = null;
        state.nodeDetail = null;
        if (!state.modalOpen) paint();
      } else {
        state.connError = true;
      }
    } finally {
      state.refreshing = false;
      updateSync();
      if (state.refreshQueued) {
        state.refreshQueued = false;
        if (state.user) runRefresh(false);
      }
    }
  }

  function refreshNow() {
    if (!state.user) return Promise.resolve();
    state.lastPollAt = Date.now();
    return runRefresh(false);
  }

  async function navigate() {
    if (!state.user) return;
    const route = parseHash();
    state.route = route;
    state.loading = true;
    state.loadError = '';
    state.detailError = '';
    state.serverDetail = null;
    state.nodeDetail = null;
    state.audit = null;
    state.settings = null;
    state.history.server = null;
    state.history.node = null;
    state.viewFormDirty = false;
    state.lastPollAt = Date.now();
    setActiveNav(route.name);
    paint();
    await runRefresh(true);
  }

  function updateSync() {
    const dot = document.getElementById('live-dot');
    const txt = document.getElementById('sync-text');
    if (!dot || !txt) return;
    if (state.connError) {
      dot.classList.add('off');
      txt.textContent = t("قطع ارتباط با پنل — تلاش مجدد…");
      return;
    }
    dot.classList.remove('off');
    if (!state.lastSync) { txt.textContent = t("در حال همگام‌سازی…"); return; }
    const sec = Math.max(0, Math.floor((Date.now() - state.lastSync) / 1000));
    if (sec < 5) txt.textContent = t("همگام");
    else if (sec < 60) txt.textContent = t("همگام‌سازی {0} ثانیه پیش", sec);
    else txt.textContent = t("همگام‌سازی {0} دقیقه پیش", Math.floor(sec / 60));
  }

  function updateSetupCountdown() {
    const el = document.getElementById('setup-token-remaining');
    if (!el || !state.setup || !state.setup.tokenExpiresAt) return;
    const remaining = Math.max(0, Math.ceil(state.setup.tokenExpiresAt - Date.now() / 1000));
    if (remaining <= 0) {
      const box = document.getElementById('setup-token-status');
      if (box) {
        box.classList.remove('ok');
        box.classList.add('warn');
        box.innerHTML = t("اعتبار توکن راه‌اندازی تمام شد. روی سرور دستور <code dir=\"ltr\">sudo nodeguard-setup-token</code> را اجرا کنید تا توکن جدید بگیرید، سپس صفحه را بازخوانی کنید.");
      }
      state.setup = null;
      return;
    }
    el.textContent = fmtDuration(remaining);
  }

  function tick() {
    updateSetupCountdown();
    if (!state.user) return;
    updateSync();
    if (state.modalOpen || document.hidden || state.viewFormDirty) return;
    if (state.refreshing) return;
    if (Date.now() - state.lastPollAt < POLL_MS - 500) return;
    const active = document.activeElement;
    if (active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName)) return;
    state.lastPollAt = Date.now();
    runRefresh(false);
  }

  // ------------------------------------------------------------------ //
  // Small UI helpers
  // ------------------------------------------------------------------ //

  function setFormError(form, message) {
    const el = form.querySelector('.form-error');
    if (el) el.textContent = message || '';
  }

  function fv(form, name) {
    const el = form.elements.namedItem(name);
    return el ? String(el.value || '') : '';
  }

  function fc(form, name) {
    const el = form.elements.namedItem(name);
    return Boolean(el && el.checked);
  }

  function handleActionError(err) {
    if (err && err.status === 401) { sessionExpired(); return; }
    toast((err && err.message) || t("خطا در انجام عملیات"), 'bad', 6000);
  }

  async function runAction(el, fn) {
    if (el && el.dataset) {
      if (el.dataset.working === '1') return;
      el.dataset.working = '1';
      el.disabled = true;
    }
    try {
      await fn();
    } catch (err) {
      handleActionError(err);
    } finally {
      if (el && el.dataset) {
        delete el.dataset.working;
        el.disabled = false;
      }
    }
  }

  function findNode(id) {
    const target = Number(id);
    const lists = [];
    if (state.nodeDetail && state.nodeDetail.node) lists.push([state.nodeDetail.node]);
    if (state.serverDetail && state.serverDetail.nodes) lists.push(state.serverDetail.nodes);
    if (state.overview && state.overview.nodes) lists.push(state.overview.nodes);
    for (const list of lists) {
      const found = list.find((x) => Number(x.id) === target);
      if (found) return found;
    }
    return null;
  }

  function findServer(id) {
    const target = Number(id);
    if (state.serverDetail && state.serverDetail.server && Number(state.serverDetail.server.id) === target) {
      return state.serverDetail.server;
    }
    const list = (state.overview && state.overview.servers) || [];
    return list.find((x) => Number(x.id) === target) || null;
  }

  async function waitCommand(commandId, opts = {}) {
    const timeoutMs = opts.timeoutMs || 75000;
    const interval = opts.interval || 700;
    const deadline = Date.now() + timeoutMs;
    let last = null;
    let ticks = 0;
    while (Date.now() < deadline) {
      try {
        const res = await api(`/commands/${commandId}`);
        last = res && res.command ? res.command : null;
      } catch (err) {
        if (err && err.status === 401) throw err;
        /* transient failure: keep polling */
      }
      if (last && (last.status === 'done' || last.status === 'failed' || last.status === 'timeout')) return last;
      ticks += 1;
      if (opts.onTick) { try { opts.onTick(last, ticks); } catch (err) { /* ignore */ } }
      await sleep(interval);
    }
    return last;
  }

  function renderCommandResult(cmd, outEl, statusEl, opts = {}) {
    const status = cmd ? cmd.status : '';
    const text = cmd && cmd.output ? localizeOutput(cmd.output).replace(/\s+$/, '') : '';
    const cmdError = cmd && cmd.error ? localizeOutput(cmd.error) : '';
    if (status === 'done') {
      if (statusEl) { statusEl.textContent = t("موفق"); statusEl.className = 'output-ok text-sm'; }
      if (outEl) outEl.textContent = text || t("(خروجی خالی)");
    } else if (status === 'failed' || status === 'timeout') {
      if (statusEl) { statusEl.textContent = status === 'timeout' ? t("مهلت تمام شد") : t("ناموفق"); statusEl.className = 'output-fail text-sm'; }
      const errText = cmdError ? `✕ ${cmdError}` : (status === 'timeout' ? t("✕ مهلت اجرا تمام شد.") : t("✕ دستور با خطا مواجه شد."));
      if (outEl) outEl.textContent = text ? `${text}\n\n${errText}` : errText;
    } else {
      if (statusEl) { statusEl.textContent = t("پاسخی نرسید"); statusEl.className = 'output-fail text-sm'; }
      const errText = cmdError ? `✕ ${cmdError}` : `✕ ${opts.pendingText || t("پاسخی از ایجنت دریافت نشد؛ ممکن است سرور آفلاین شده باشد.")}`;
      if (outEl) outEl.textContent = text ? `${text}\n\n${errText}` : errText;
    }
  }

  async function serverCommand(el, kind, opts) {
    const serverId = Number(el.dataset.serverId);
    const res = await api(`/servers/${serverId}/commands`, { method: 'POST', body: { kind, payload: {} } });
    toast(opts.sent, 'info', 2500);
    const cmd = await waitCommand(res.command.id, { timeoutMs: opts.timeoutMs || 60000 });
    if (cmd && cmd.status === 'done') {
      toast(opts.done(localizeOutput(String(cmd.output || '').trim()), cmd), 'ok', 6000);
    } else if (cmd && (cmd.status === 'failed' || cmd.status === 'timeout')) {
      const err = localizeOutput(cmd.error || cmd.output || t("خطای نامشخص")).trim();
      toast(`${opts.fail} ${err}`, 'bad', 8000);
    } else {
      toast(t("{0} زمان انتظار برای پاسخ ایجنت به پایان رسید (ممکن است سرور آفلاین شده باشد).", opts.fail), 'bad', 8000);
    }
    refreshNow();
  }

  // ------------------------------------------------------------------ //
  // Session / generic actions
  // ------------------------------------------------------------------ //

  function actLogout() {
    runAction(null, async () => {
      try { await api('/auth/logout', { method: 'POST' }); } catch (err) { /* already logged out */ }
      state.user = null;
      state.me = null;
      state.overview = null;
      state.serverDetail = null;
      state.nodeDetail = null;
      state.settings = null;
      state.audit = null;
      state.modalOpen = false;
      state.modal = null;
      state.confirmCallback = null;
      const root = document.getElementById('modal-root');
      if (root) root.innerHTML = '';
      renderLogin();
    });
  }

  function actConfirmOk() {
    const cb = state.confirmCallback;
    state.confirmCallback = null;
    closeModal();
    if (typeof cb === 'function') {
      Promise.resolve().then(cb).catch((err) => {
        if (err && err.status === 401) { sessionExpired(); return; }
        toast((err && err.message) || t("خطا در انجام عملیات"), 'bad', 6000);
      });
    }
  }

  async function actCopy(el) {
    const targetId = el.dataset.copyTarget;
    let text = el.dataset.copyText || '';
    if (targetId) {
      const targetEl = document.getElementById(targetId);
      text = targetEl ? (targetEl.textContent || '') : '';
    }
    if (!text) { toast(t("متنی برای کپی وجود ندارد."), 'warn'); return; }
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        ok = true;
      }
    } catch (err) { ok = false; }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.top = '0';
        ta.style.left = '0';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        ta.setSelectionRange(0, text.length);
        ok = document.execCommand('copy');
        ta.remove();
      } catch (err) { ok = false; }
    }
    if (ok) toast(t("متن کپی شد."), 'ok', 2000);
    else toast(t("کپی خودکار ناموفق بود؛ متن را دستی انتخاب و کپی کنید."), 'warn');
  }

  // ------------------------------------------------------------------ //
  // Servers: create / install command / edit / delete / commands
  // ------------------------------------------------------------------ //

  function actOpenAddServer() {
    openModal({
      title: t("{0} افزودن سرور جدید", ico('plus')),
      body: t("<form data-form=\"create-server\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"srv-name\">نام سرور</label>\n            <input id=\"srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" placeholder=\"مثلاً: Germany-1\" autocomplete=\"off\" required>\n            <span class=\"help\">این نام فقط برای نمایش در پنل است.</span></div>\n          <div class=\"field\"><label for=\"srv-notes\">یادداشت (اختیاری)</label>\n            <input id=\"srv-notes\" name=\"notes\" type=\"text\" maxlength=\"400\" placeholder=\"مثلاً: مکان، ارائه‌دهنده، توضیح\"></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"insecure\"><span>پنل گواهی TLS معتبر ندارد (self-signed)\n            <span class=\"help\">در صورت فعال بودن، به curl گزینه <span class=\"mono\">-k</span> و به ایجنت <span class=\"mono\">--insecure</span> اضافه می‌شود. برای پنل HTTPS با گواهی معتبر این گزینه را خاموش بگذارید.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ایجاد سرور و دریافت دستور نصب</button>\n          </div>\n        </form>"),
    });
  }

  function showInstallModal(data, insecure, wasEnrolled) {
    const server = (data && data.server) || {};
    const cmd = (data && data.install_command) || '';
    const serverId = server.id;
    openModal({
      size: 'wide',
      title: t("{0} نصب ایجنت روی سرور «{1}»", ico('terminal'), esc(server.name || '')),
      body: t("<div class=\"banner ok\"><span class=\"b-ico\">✓</span><div>سرور در پنل ثبت شد. برای اتصال، دستور زیر را روی <b>سرور مقصد</b> (همان سروری که PasarGuard یا Rebecca روی آن نصب است) با دسترسی root اجرا کنید. ایجنت فقط از سمت سرور به پنل متصل می‌شود و نیازی به باز کردن پورت ورودی روی سرور مقصد نیست.</div></div>\n        <div class=\"code-head\"><span class=\"field-label\">دستور نصب یک‌خطی</span>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"copy\" data-copy-target=\"install-command\">{0} کپی</button></div>\n        <div class=\"code-wrap\"><pre class=\"code-block\" id=\"install-command\">{1}</pre></div>\n        <div class=\"flex-between mt-1 text-sm muted\"><span>اعتبار توکن نصب تا {2} (یک‌بارمصرف)</span><span>سرور #{3}</span></div>\n        <div class=\"divider\"></div>\n        <label class=\"check-row\"><input type=\"checkbox\" id=\"install-insecure\" {4}><span>گواهی TLS پنل معتبر نیست (افزودن <span class=\"mono\">-k</span> و <span class=\"mono\">--insecure</span>)\n          <span class=\"help\">اگر پنل با HTTPS و گواهی self-signed در دسترس است این گزینه را فعال کنید و روی «ساخت توکن جدید» بزنید.</span></span></label>\n        <div class=\"flex\">\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"regen-install\" data-server-id=\"{5}\">{6} ساخت توکن جدید با این تنظیم</button>\n          <span class=\"muted text-sm\">{7}</span>\n        </div>\n        <ul class=\"concept-list mt-2\">\n          <li><span class=\"step-num\">۱</span><span>با کاربر root وارد سرور مقصد شوید (از طریق SSH یا کنسول ارائه‌دهنده).</span></li>\n          <li><span class=\"step-num\">۲</span><span>دستور بالا را کپی و اجرا کنید؛ اسکریپت، ایجنت را در <span class=\"mono\">/opt/nodeguard-agent</span> نصب کرده و سرویس <span class=\"mono\">nodeguard-agent</span> را راه‌اندازی می‌کند.</span></li>\n          <li><span class=\"step-num\">۳</span><span>به همین پنل برگردید؛ سرور تا چند ثانیه «آنلاین» می‌شود و نودهای PasarGuard (داکر) و Rebecca (باینری یا داکر) به‌صورت خودکار شناسایی می‌شوند.</span></li>\n        </ul>", ico('copy', 13), esc(cmd), esc(fmtDateTime(data && data.enroll_expires_at)), esc(serverId), insecure ? 'checked' : '', esc(serverId), ico('refresh', 13), wasEnrolled ? t("توکن قبلی باطل می‌شود و اتصال فعلی ایجنت تا اجرای دستور جدید قطع خواهد شد.") : t("با ساخت توکن جدید، توکن قبلی (در صورت وجود) باطل می‌شود.")),
      foot: t("<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">بستن</button>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"copy\" data-copy-target=\"install-command\">{0} کپی دستور نصب</button>", ico('copy', 14)),
    });
  }

  async function submitCreateServer(form) {
    setFormError(form, '');
    const name = fv(form, 'name').trim();
    const notes = fv(form, 'notes').trim();
    const insecure = fc(form, 'insecure');
    if (!name) { setFormError(form, t("نام سرور را وارد کنید.")); return; }
    const data = await api('/servers', { method: 'POST', body: { name, notes, insecure } });
    closeModal();
    toast(t("سرور «{0}» ساخته شد. حالا دستور نصب را روی آن اجرا کنید.", name), 'ok', 6000);
    showInstallModal(data, insecure, false);
  }

  function actEditServer(el) {
    const id = Number(el.dataset.serverId);
    const srv = findServer(id);
    if (!srv) { toast(t("سرور پیدا نشد؛ صفحه را بروزرسانی کنید."), 'bad'); return; }
    openModal({
      title: t("{0} ویرایش سرور", ico('edit')),
      body: t("<form data-form=\"edit-server\" data-server-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          <div class=\"field\"><label for=\"edit-srv-name\">نام سرور</label>\n            <input id=\"edit-srv-name\" name=\"name\" type=\"text\" maxlength=\"80\" value=\"{1}\" required></div>\n          <div class=\"field\"><label for=\"edit-srv-notes\">یادداشت</label>\n            <textarea id=\"edit-srv-notes\" name=\"notes\" maxlength=\"400\" style=\"font-family:inherit;min-height:70px\">{2}</textarea></div>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ذخیره تغییرات</button>\n          </div>\n        </form>", id, esc(srv.name), esc(srv.notes || '')),
    });
  }

  async function submitEditServer(form) {
    setFormError(form, '');
    const id = Number(form.dataset.serverId);
    const name = fv(form, 'name').trim();
    const notes = fv(form, 'notes').trim();
    if (!name) { setFormError(form, t("نام سرور را وارد کنید.")); return; }
    await api(`/servers/${id}`, { method: 'PATCH', body: { name, notes } });
    closeModal();
    toast(t("اطلاعات سرور ذخیره شد."), 'ok');
  }

  function actReenroll(el) {
    const id = Number(el.dataset.serverId);
    const srv = findServer(id);
    if (!srv) { toast(t("سرور پیدا نشد؛ صفحه را بروزرسانی کنید."), 'bad'); return; }
    const issue = (insecure) => {
      runAction(el, async () => {
        const data = await api(`/servers/${id}/enroll_token`, { method: 'POST', body: { insecure } });
        showInstallModal(data, insecure, srv.status !== 'pending');
        refreshNow();
      });
    };
    if (srv.status === 'pending') {
      issue(false);
      return;
    }
    confirmDialog({
      title: t("توکن نصب جدید"),
      message: t("با ساخت توکن جدید برای سرور «{0}»، توکن فعلی ایجنت باطل می‌شود و ارتباط ایجنت با پنل قطع خواهد شد. برای اتصال مجدد باید دستور نصب جدید را روی آن سرور اجرا کنید.", esc(srv.name)),
      confirmLabel: t("ساخت توکن جدید"),
      danger: true,
      onConfirm: () => issue(false),
    });
  }

  function actRegenInstall(el) {
    const serverId = Number(el.dataset.serverId);
    const insecureEl = document.getElementById('install-insecure');
    const insecure = Boolean(insecureEl && insecureEl.checked);
    runAction(el, async () => {
      const data = await api(`/servers/${serverId}/enroll_token`, { method: 'POST', body: { insecure } });
      toast(t("توکن نصب جدید ساخته شد؛ توکن قبلی باطل شد."), 'ok');
      showInstallModal(data, insecure, true);
      refreshNow();
    });
  }

  function actDeleteServer(el) {
    const id = Number(el.dataset.serverId);
    const srv = findServer(id);
    const name = srv ? srv.name : `#${id}`;
    confirmDialog({
      title: t("حذف سرور"),
      message: t("سرور «{0}» به همراه همه نودها، تنظیمات محدودیت و تاریخچه آن از پنل حذف می‌شود. ایجنت روی آن سرور دیگر متصل نخواهد شد.<br><br><span class=\"muted\">این عملیات برگشت‌پذیر نیست. برای حذف کامل، سرویس ایجنت را روی خود سرور هم متوقف کنید: <span class=\"mono\">systemctl disable --now nodeguard-agent</span></span>", esc(name)),
      confirmLabel: t("حذف سرور"),
      danger: true,
      onConfirm: () => runAction(null, async () => {
        await api(`/servers/${id}`, { method: 'DELETE' });
        toast(t("سرور «{0}» حذف شد.", name), 'ok');
        if (state.route.name === 'server' && state.route.params.id === id) goto('#/servers');
        else refreshNow();
      }),
    });
  }

  function actServerDiscover(el) {
    runAction(el, async () => {
      await serverCommand(el, 'discover', {
        sent: t("درخواست اسکن نودها ارسال شد…"),
        timeoutMs: 60000,
        done: (out) => t("اسکن نودها انجام شد.{0}", out ? ` (${out})` : ''),
        fail: t("اسکن نودها ناموفق بود:"),
      });
    });
  }

  function actAgentUpdate(el) {
    runAction(el, async () => {
      await serverCommand(el, 'agent.update', {
        sent: t("درخواست به‌روزرسانی ایجنت ارسال شد…"),
        timeoutMs: 60000,
        done: (out) => out || t("ایجنت به آخرین نسخه به‌روزرسانی شد."),
        fail: t("به‌روزرسانی ایجنت ناموفق بود:"),
      });
      setTimeout(() => { if (state.user) refreshNow(); }, 2500);
    });
  }

  function actOpenShell(el) {
    const serverId = Number(el.dataset.serverId);
    const srv = findServer(serverId);
    openModal({
      size: 'wide',
      title: t("{0} ترمینال شل — {1}", ico('terminal'), esc(srv ? srv.name : `#${serverId}`)),
      body: t("<form data-form=\"shell-run\" data-server-id=\"{0}\" novalidate>\n          <div class=\"banner warn\"><span class=\"b-ico\">!</span><div>دستور با کاربر <b>root</b> روی سرور اجرا می‌شود؛ با دقت عمل کنید. خروجی دستور به‌صورت متن ساده نمایش داده می‌شود و مهلت اجرا حداکثر ۶۰ ثانیه است.</div></div>\n          <div class=\"field\"><label for=\"shell-command\">دستور</label>\n            <textarea id=\"shell-command\" name=\"command\" rows=\"3\" spellcheck=\"false\" placeholder=\"مثلاً: docker ps --format '{{.Names}} {{.Status}}'\"></textarea></div>\n          <div class=\"flex\" style=\"align-items:flex-end\">\n            <div class=\"field\" style=\"width:130px;margin-bottom:0\"><label for=\"shell-timeout\">مهلت (ثانیه)</label>\n              <input id=\"shell-timeout\" name=\"timeout\" type=\"number\" min=\"1\" max=\"60\" step=\"1\" value=\"30\" dir=\"ltr\"></div>\n            <button type=\"submit\" class=\"btn btn-primary\">{1} اجرا</button>\n          </div>\n          <div class=\"form-error mt-1\"></div>\n          <div class=\"code-head mt-1\"><span class=\"muted text-sm\">خروجی</span><span id=\"shell-status\" class=\"muted text-sm\">—</span></div>\n          <pre class=\"code-block shell-output\" id=\"shell-output\">هنوز دستوری اجرا نشده است.</pre>\n        </form>", serverId, ico('play', 13)),
      foot: t("<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">بستن</button>"),
    });
  }

  async function submitShellRun(form) {
    const serverId = Number(form.dataset.serverId);
    const command = fv(form, 'command').trim();
    let timeout = parseInt(fv(form, 'timeout'), 10);
    if (!Number.isFinite(timeout)) timeout = 30;
    timeout = Math.max(1, Math.min(60, timeout));
    setFormError(form, '');
    if (!command) { setFormError(form, t("دستور را وارد کنید.")); return; }
    const out = document.getElementById('shell-output');
    const status = document.getElementById('shell-status');
    if (out) out.textContent = t("⏳ در حال ارسال دستور به ایجنت…");
    if (status) { status.textContent = t("در حال اجرا…"); status.className = 'output-running text-sm'; }
    let res;
    try {
      res = await api(`/servers/${serverId}/commands`, { method: 'POST', body: { kind: 'cmd.exec', payload: { command, timeout } } });
    } catch (err) {
      if (out) out.textContent = `✕ ${(err && err.message) || t("ارسال دستور ناموفق بود.")}`;
      if (status) { status.textContent = t("خطا"); status.className = 'output-fail text-sm'; }
      return;
    }
    const cmd = await waitCommand(res.command.id, {
      timeoutMs: (timeout + 30) * 1000,
      onTick: (c) => {
        if (!c || !out || !out.isConnected) return;
        if (c.status === 'sent') out.textContent = t("⏳ ایجنت دستور را دریافت کرد و در حال اجراست…");
      },
    });
    if (!out || !out.isConnected) return;
    renderCommandResult(cmd, out, status, {
      pendingText: t("زمان انتظار برای پاسخ ایجنت به پایان رسید؛ ممکن است سرور آفلاین شده باشد یا دستور هنوز در حال اجرا باشد."),
    });
    refreshNow();
  }

  // ------------------------------------------------------------------ //
  // Nodes: limits / expiry
  // ------------------------------------------------------------------ //

  function limitStateInfo(n) {
    const hasLimit = (n.limit_bytes || 0) > 0;
    const hasExpiry = (n.expires_at || 0) > 0;
    if (n.auto_stopped) {
      return {
        text: t("توقف خودکار ({0})", limitReasonLabel(n.stop_reason)),
        tone: 'warn',
        banner: `<div class="banner warn"><span class="b-ico">!</span><div>${esc(stopReasonText(n))}</div></div>`,
      };
    }
    if (n.limit_state === 'exceeded') {
      return {
        text: t("سقف ترافیک پر شده"),
        tone: 'bad',
        banner: t("<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>مصرف این نود از سقف تعیین‌شده ({0}) گذشته است. {1} برای ادامه، سقف را افزایش دهید یا ترافیک را ریست کنید.</div></div>", esc(fmtBytes(n.limit_bytes)), n.enforce ? t("ایجنت در اولین فرصت نود را متوقف می‌کند.") : t("اعمال خودکار خاموش است؛ نود متوقف نمی‌شود.")),
      };
    }
    if (n.limit_state === 'expired') {
      return {
        text: t("محدودیت زمانی تمام شده"),
        tone: 'bad',
        banner: t("<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>زمان مجاز این نود ({0}) به پایان رسیده است. {1} برای ادامه، تاریخ انقضا را تمدید کنید یا محدودیت زمانی را بردارید.</div></div>", esc(fmtDateTime(n.expires_at)), n.enforce ? t("ایجنت در اولین فرصت نود را متوقف می‌کند.") : t("اعمال خودکار خاموش است؛ نود متوقف نمی‌شود.")),
      };
    }
    if (n.limit_state === 'off') {
      return {
        text: t("اعمال خودکار خاموش"),
        tone: 'muted',
        banner: (hasLimit || hasExpiry)
          ? t("<div class=\"banner warn\"><span class=\"b-ico\">!</span><div>سقف یا محدودیت زمانی تعیین شده اما «اعمال خودکار» خاموش است؛ ایجنت نود را متوقف نمی‌کند.</div></div>")
          : '',
      };
    }
    if (hasLimit || hasExpiry) return { text: t("در محدوده مجاز"), tone: 'ok', banner: '' };
    return { text: t("بدون محدودیت"), tone: 'muted', banner: '' };
  }

  function limitStateLabel(state) {
    switch (state) {
      case 'ok': return t("در محدوده مجاز");
      case 'exceeded': return t("سقف ترافیک پر شده");
      case 'expired': return t("محدودیت زمانی تمام شده");
      case 'off': return t("اعمال خودکار خاموش");
      default: return state || '—';
    }
  }

  function trimNum(n) {
    return String(Number(Number(n).toFixed(4)));
  }

  function splitLimitBytes(bytes) {
    const value = Number(bytes) || 0;
    if (value <= 0) return { value: '', unit: 'GB' };
    if (value >= TIB) return { value: trimNum(value / TIB), unit: 'TB' };
    return { value: trimNum(value / GIB), unit: 'GB' };
  }

  function toLocalInput(ts) {
    if (!ts) return '';
    const d = new Date(Number(ts) * 1000);
    const pad = (x) => String(x).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function actOpenNodeLimits(el) {
    const nodeId = Number(el.dataset.nodeId);
    const n = findNode(nodeId);
    if (!n) { toast(t("نود پیدا نشد؛ صفحه را بروزرسانی کنید."), 'bad'); return; }
    const lim = splitLimitBytes(n.limit_bytes || 0);
    const hasExpiry = (n.expires_at || 0) > 0;
    const info = limitStateInfo(n);
    openModal({
      size: 'wide',
      title: t("{0} محدودیت‌ها — {1}", ico('shield'), esc(n.display_name)),
      body: t("<form data-form=\"node-limits\" data-node-id=\"{0}\" novalidate>\n          <div class=\"form-error\"></div>\n          {1}\n          <div class=\"form-grid\">\n            <div class=\"field\"><label for=\"lim-alias\">نام نمایشی (اختیاری)</label>\n              <input id=\"lim-alias\" name=\"alias\" type=\"text\" maxlength=\"80\" value=\"{2}\" placeholder=\"{3}\" autocomplete=\"off\">\n              <span class=\"help\">اگر خالی باشد نام اصلی نود نمایش داده می‌شود.</span></div>\n            <div class=\"field\"><label for=\"lim-value\">سقف ترافیک</label>\n              <div class=\"input-row\">\n                <input id=\"lim-value\" name=\"limit_value\" type=\"number\" min=\"0\" step=\"any\" inputmode=\"decimal\" value=\"{4}\" placeholder=\"بدون سقف\" dir=\"ltr\">\n                <select name=\"limit_unit\" aria-label=\"واحد سقف ترافیک\">\n                  <option value=\"GB\" {5}>گیگابایت</option>\n                  <option value=\"TB\" {6}>ترابایت</option>\n                </select>\n              </div>\n              <span class=\"help\">خالی یا ۰ یعنی بدون سقف. مصرف فعلی: {7}</span></div>\n          </div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"expiry_enabled\" id=\"lim-expiry-enabled\" {8}><span>محدودیت زمانی (تاریخ انقضا)\n            <span class=\"help\">پس از این زمان نود به‌صورت خودکار متوقف می‌شود.</span></span></label>\n          <div class=\"field\"><label for=\"lim-expires\">تاریخ و ساعت انقضا</label>\n            <input id=\"lim-expires\" name=\"expires_at\" type=\"datetime-local\" value=\"{9}\">\n            <div class=\"btn-group mt-1\">\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"7\">+ ۷ روز</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"30\">+ ۳۰ روز</button>\n              <button type=\"button\" class=\"btn btn-xs\" data-action=\"expiry-preset\" data-days=\"90\">+ ۹۰ روز</button>\n              <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"expiry-preset\" data-days=\"0\">پاک کردن</button>\n            </div></div>\n          <label class=\"check-row\"><input type=\"checkbox\" name=\"enforce\" id=\"lim-enforce\" {10}><span>اعمال خودکار محدودیت\n            <span class=\"help\">وقتی فعال باشد، ایجنت به‌محض رسیدن به سقف یا گذشتن زمان نود را متوقف می‌کند و پس از افزایش سقف، تمدید یا ریست ترافیک دوباره آن را روشن می‌کند. نودی که دستی متوقف شده باشد روشن نمی‌شود.</span></span></label>\n          <div class=\"form-actions\">\n            <button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">انصراف</button>\n            <button type=\"submit\" class=\"btn btn-primary\">ذخیره محدودیت‌ها</button>\n          </div>\n        </form>", nodeId, info.banner, esc(n.alias || ''), esc(n.name || ''), esc(lim.value), lim.unit === 'GB' ? 'selected' : '', lim.unit === 'TB' ? 'selected' : '', esc(n.traffic_ok ? fmtBytes(n.traffic_used) : '—'), hasExpiry ? 'checked' : '', esc(toLocalInput(n.expires_at)), n.enforce ? 'checked' : ''),
    });
  }

  function actExpiryPreset(el) {
    const days = Number(el.dataset.days || 0);
    const enabled = document.getElementById('lim-expiry-enabled');
    const input = document.getElementById('lim-expires');
    if (!input) return;
    if (!days) {
      input.value = '';
      if (enabled) enabled.checked = false;
      return;
    }
    const target = Math.floor((Date.now() + days * 86400 * 1000) / 60000) * 60;
    input.value = toLocalInput(target);
    if (enabled) enabled.checked = true;
  }

  async function submitNodeLimits(form) {
    const nodeId = Number(form.dataset.nodeId);
    setFormError(form, '');
    const alias = fv(form, 'alias').trim();
    const raw = fv(form, 'limit_value').trim();
    const unit = fv(form, 'limit_unit') === 'TB' ? TIB : GIB;
    let limitBytes = 0;
    if (raw !== '') {
      const value = Number(raw);
      if (!Number.isFinite(value) || value < 0) { setFormError(form, t("سقف ترافیک باید عددی بزرگ‌تر یا مساوی صفر باشد.")); return; }
      limitBytes = Math.round(value * unit);
      if (limitBytes > 1e15) { setFormError(form, t("سقف ترافیک بیش از حد بزرگ است.")); return; }
    }
    let expiresAt = 0;
    if (fc(form, 'expiry_enabled')) {
      const dt = fv(form, 'expires_at');
      if (!dt) { setFormError(form, t("تاریخ و ساعت انقضا را مشخص کنید یا گزینه محدودیت زمانی را بردارید.")); return; }
      const ms = new Date(dt).getTime();
      if (!Number.isFinite(ms)) { setFormError(form, t("تاریخ انقضا نامعتبر است.")); return; }
      expiresAt = Math.floor(ms / 1000);
      if (expiresAt <= 0) { setFormError(form, t("تاریخ انقضا نامعتبر است.")); return; }
    }
    const enforce = fc(form, 'enforce');
    const res = await api(`/nodes/${nodeId}`, {
      method: 'PATCH',
      body: { alias, limit_bytes: limitBytes, expires_at: expiresAt, enforce },
    });
    closeModal();
    const n = res && res.node;
    const nowOver = n && n.enforce && ((n.limit_bytes > 0 && n.traffic_used >= n.limit_bytes) || (n.expires_at > 0 && n.expires_in !== null && n.expires_in <= 0));
    if (n && n.auto_stopped) {
      toast(t("محدودیت ذخیره شد؛ محدودیت همچنان فعال است و نود متوقف می‌ماند."), 'warn', 6000);
    } else if (nowOver && n.state === 'running') {
      toast(t("محدودیت ذخیره شد؛ نود تا چند لحظه دیگر توسط ایجنت متوقف می‌شود."), 'warn', 6000);
    } else if (nowOver) {
      toast(t("محدودیت ذخیره شد؛ تا زمانی که محدودیت برداشته نشود نود روشن نمی‌شود."), 'warn', 6000);
    } else {
      toast(t("محدودیت‌های نود ذخیره شد."), 'ok');
    }
  }

  // ------------------------------------------------------------------ //
  // Nodes: power actions / traffic reset
  // ------------------------------------------------------------------ //

  function actNodeAction(el) {
    const nodeId = Number(el.dataset.nodeId);
    const kind = el.dataset.kind;
    const n = findNode(nodeId);
    const name = n ? n.display_name : `#${nodeId}`;
    const label = kind === 'start' ? t("روشن‌کردن") : (kind === 'stop' ? t("توقف") : t("ری‌استارت"));
    const doIt = () => runAction(el, async () => {
      const res = await api(`/nodes/${nodeId}/action`, { method: 'POST', body: { action: kind } });
      toast(t("دستور {0} نود «{1}» ارسال شد؛ در انتظار پاسخ ایجنت…", label, name), 'info', 2500);
      const cmd = await waitCommand(res.command.id, { timeoutMs: 90000 });
      if (cmd && cmd.status === 'done') {
        toast(t("نود «{0}»: {1} با موفقیت انجام شد.", name, label), 'ok');
      } else {
        const msg = cmd && (cmd.error || cmd.output) ? localizeOutput(cmd.error || cmd.output).trim() : t("پاسخی از ایجنت دریافت نشد.");
        toast(t("{0} نود «{1}» ناموفق بود: {2}", label, name, msg), 'bad', 9000);
      }
      refreshNow();
    });
    if (kind === 'start') { doIt(); return; }
    confirmDialog({
      title: kind === 'stop' ? t("توقف این نود") : t("ری‌استارت این نود"),
      message: kind === 'stop'
        ? t("نود «{0}» متوقف شود؟ کاربران متصل به این نود قطع می‌شوند. توقف دستی با توقف خودکار محدودیت تفاوت دارد: پس از برداشتن محدودیت‌ها نود به‌صورت خودکار روشن نمی‌شود.", esc(name))
        : t("نود «{0}» ری‌استارت شود؟ اتصال کاربران این نود برای چند لحظه قطع می‌شود.", esc(name)),
      confirmLabel: label,
      danger: kind === 'stop',
      onConfirm: doIt,
    });
  }

  function actDeleteNode(el) {
    const nodeId = Number(el.dataset.nodeId);
    const n = findNode(nodeId);
    const name = n ? n.display_name : `#${nodeId}`;
    confirmDialog({
      title: t("حذف نود"),
      message: t("نود «{0}» به‌طور کامل از روی سرور حذف می‌شود: سرویس systemd یا کانتینر داکر، پوشه برنامه و پوشه داده آن پاک می‌شوند و ردیف نود از پنل حذف خواهد شد.<br><br><span class=\"muted\">این عملیات برگشت‌پذیر نیست و فقط وقتی نود روی سرور آنلاین باشد انجام می‌شود.</span>", esc(name)),
      confirmLabel: t("حذف نود"),
      danger: true,
      onConfirm: () => runAction(null, async () => {
        const res = await api(`/nodes/${nodeId}`, { method: 'DELETE' });
        toast(t("درخواست حذف نود «{0}» ارسال شد؛ در انتظار پاسخ ایجنت…", name), 'info', 2500);
        const cmd = await waitCommand(res.command.id, { timeoutMs: 120000 });
        if (cmd && cmd.status === 'done') {
          toast(t("نود «{0}» حذف شد.", name), 'ok');
          if (state.route.name === 'node' && state.route.params.id === nodeId) goto('#/nodes');
          else refreshNow();
        } else {
          const msg = cmd && (cmd.error || cmd.output) ? localizeOutput(cmd.error || cmd.output).trim() : t("پاسخی از ایجنت دریافت نشد.");
          toast(t("حذف نود «{0}» ناموفق بود: {1}", name, msg), 'bad', 9000);
          refreshNow();
        }
      }),
    });
  }

  function actResetTraffic(el) {
    const nodeId = Number(el.dataset.nodeId);
    const n = findNode(nodeId);
    const name = n ? n.display_name : `#${nodeId}`;
    confirmDialog({
      title: t("ریست شمارنده ترافیک"),
      message: t("شمارنده مصرف نود «{0}» از همین لحظه از صفر شروع می‌شود.<br><br><span class=\"muted\">شمارنده‌های ترافیک Xray روی خود نود پاک نمی‌شوند؛ فقط مبنای محاسبه در پنل جابه‌جا می‌شود. اگر نود به‌دلیل سقف ترافیک به‌صورت خودکار متوقف شده باشد، پس از رسیدن مبنای جدید به ایجنت (در صورت فعال بودن اعمال خودکار و باقی‌بودن سقف) دوباره روشن می‌شود.</span>", esc(name)),
      confirmLabel: t("ریست ترافیک"),
      danger: true,
      onConfirm: () => runAction(null, async () => {
        await api(`/nodes/${nodeId}/reset_traffic`, { method: 'POST' });
        toast(t("شمارنده ترافیک ریست شد."), 'ok');
        refreshNow();
      }),
    });
  }

  // ------------------------------------------------------------------ //
  // Nodes: logs
  // ------------------------------------------------------------------ //

  function actOpenNodeLogs(el) {
    const nodeId = Number(el.dataset.nodeId);
    const n = findNode(nodeId);
    openModal({
      size: 'wide',
      title: t("{0} لاگ‌ها — {1}", ico('logs'), esc(n ? n.display_name : `#${nodeId}`)),
      body: t("<div class=\"log-toolbar\">\n          <label class=\"muted text-sm\" for=\"node-logs-lines\">تعداد خطوط:</label>\n          <select id=\"node-logs-lines\" data-logs-lines>\n            <option value=\"50\">۵۰</option>\n            <option value=\"120\" selected>۱۲۰</option>\n            <option value=\"300\">۳۰۰</option>\n            <option value=\"600\">۶۰۰</option>\n          </select>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"node-logs-reload\" data-node-id=\"{0}\">{1} بروزرسانی</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"copy\" data-copy-target=\"node-logs-output\">{2} کپی</button>\n          <span id=\"node-logs-status\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">—</span>\n        </div>\n        <pre class=\"code-block shell-output\" id=\"node-logs-output\">⏳ در حال دریافت لاگ‌ها…</pre>", nodeId, ico('refresh', 13), ico('copy', 13)),
      foot: t("<button type=\"button\" class=\"btn btn-ghost\" data-action=\"close-modal\">بستن</button>"),
    });
    loadNodeLogs(nodeId);
  }

  async function loadNodeLogs(nodeId) {
    const out = document.getElementById('node-logs-output');
    const statusEl = document.getElementById('node-logs-status');
    const select = document.getElementById('node-logs-lines');
    const lines = select ? (parseInt(select.value, 10) || 120) : 120;
    if (out) out.textContent = t("⏳ در حال دریافت لاگ‌ها…");
    if (statusEl) { statusEl.textContent = t("در حال اجرا…"); statusEl.className = 'output-running text-sm'; }
    try {
      const res = await api(`/nodes/${nodeId}/logs`, { method: 'POST', body: { lines } });
      const cmd = await waitCommand(res.command.id, { timeoutMs: 45000 });
      if (!out || !out.isConnected) return;
      renderCommandResult(cmd, out, statusEl, {
        pendingText: t("زمان انتظار برای دریافت لاگ‌ها به پایان رسید؛ ممکن است سرور آفلاین باشد."),
      });
    } catch (err) {
      if (err && err.status === 401) { sessionExpired(); return; }
      if (out && out.isConnected) out.textContent = `✕ ${(err && err.message) || t("دریافت لاگ‌ها ناموفق بود.")}`;
      if (statusEl && statusEl.isConnected) { statusEl.textContent = t("خطا"); statusEl.className = 'output-fail text-sm'; }
    }
  }

  function actNodeLogsReload(el) {
    const nodeId = Number(el.dataset.nodeId);
    runAction(el, async () => { await loadNodeLogs(nodeId); });
  }

  // ------------------------------------------------------------------ //
  // Misc actions: history range, node filters
  // ------------------------------------------------------------------ //

  function actHistoryRange(el) {
    const scope = el.dataset.scope === 'node' ? 'node' : 'server';
    const range = Number(el.dataset.range) || 60;
    state.historyRange[scope] = range;
    state.history[scope] = null;
    paint();
    refreshNow();
  }

  function activeNodeFilter() {
    const f = state.filters.nodes;
    return Boolean(String(f.q || '').trim() || f.server || f.kind || f.status);
  }

  function filteredNodes() {
    const all = (state.overview && state.overview.nodes) || [];
    const f = state.filters.nodes;
    const q = String(f.q || '').trim().toLowerCase();
    return all.filter((n) => {
      if (f.server && String(n.server_id) !== String(f.server)) return false;
      if (f.kind && n.kind !== f.kind) return false;
      if (f.status) {
        const running = n.present && n.state === 'running' && !n.auto_stopped;
        const stopped = n.present && n.state !== 'running' && !n.auto_stopped;
        if (f.status === 'running' && !running) return false;
        if (f.status === 'stopped' && !stopped) return false;
        if (f.status === 'limited' && !n.auto_stopped) return false;
        if (f.status === 'missing' && n.present) return false;
        if (f.status === 'over') {
          const over = (n.limit_bytes > 0 && n.traffic_used >= n.limit_bytes)
            || (n.expires_at > 0 && n.expires_in !== null && n.expires_in <= 0);
          if (!over) return false;
        }
      }
      if (q) {
        const hay = `${n.display_name || ''} ${n.name || ''} ${n.alias || ''} ${n.node_key || ''} ${n.server_name || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function actGotoNodes(el) {
    state.filters.nodes.status = el.dataset.status || '';
    goto('#/nodes');
  }

  function actClearNodeFilters() {
    state.filters.nodes = { q: '', server: '', kind: '', status: '' };
    paint();
  }

  // ------------------------------------------------------------------ //
  // Form handlers
  // ------------------------------------------------------------------ //

  async function submitLogin(form) {
    const password = fv(form, 'password');
    setFormError(form, '');
    if (!password) { setFormError(form, t("رمز عبور را وارد کنید.")); return; }
    const res = await api('/auth/login', { method: 'POST', body: { password } });
    state.user = { username: (res && res.user && res.user.username) || 'admin' };
    state.authScreen = 'app';
    state.loginNotice = '';
    state.setupInfo = null;
    try { state.me = await api('/me'); } catch (err) { state.me = { username: state.user.username }; }
    state.overview = null;
    state.settings = null;
    state.audit = null;
    state.lastSync = 0;
    state.connError = false;
    const root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
    if (!location.hash || location.hash === '#') {
      try { history.replaceState(null, '', '#/'); } catch (err) { /* ignore */ }
    }
    renderShell();
    await navigate();
  }

  async function submitSetup(form) {
    setFormError(form, '');
    const token = fv(form, 'token').trim();
    const password = fv(form, 'password');
    const password2 = fv(form, 'password2');
    if (!token) { setFormError(form, t("توکن راه‌اندازی را وارد کنید.")); return; }
    if (password.length < 8) { setFormError(form, t("رمز عبور باید حداقل ۸ کاراکتر باشد.")); return; }
    if (password !== password2) { setFormError(form, t("تکرار رمز عبور مطابقت ندارد.")); return; }
    const res = await api('/setup', { method: 'POST', body: { token, password } });
    state.setup = null;
    state.setupInfo = null;
    state.user = { username: (res && res.user && res.user.username) || 'admin' };
    state.authScreen = 'app';
    state.loginNotice = '';
    try { state.me = await api('/me'); } catch (err) { state.me = { username: state.user.username }; }
    state.overview = null;
    state.settings = null;
    state.audit = null;
    state.lastSync = 0;
    state.connError = false;
    const root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
    if (!location.hash || location.hash === '#') {
      try { history.replaceState(null, '', '#/'); } catch (err) { /* ignore */ }
    }
    renderShell();
    await navigate();
    toast(t("حساب مدیر ساخته شد؛ به NodeGuard خوش آمدید."), 'ok');
  }

  async function submitSettings(form) {
    setFormError(form, '');
    const publicUrl = fv(form, 'public_url').trim();
    const retention = Number(fv(form, 'retention_days').trim());
    const push = Number(fv(form, 'push_interval').trim());
    const sample = Number(fv(form, 'sample_interval').trim());
    if (!Number.isInteger(retention) || retention < 1 || retention > 90) {
      setFormError(form, t("مدت نگهداری تاریخچه باید عددی صحیح بین ۱ تا ۹۰ روز باشد."));
      return;
    }
    if (!Number.isInteger(push) || push < 2 || push > 60) {
      setFormError(form, t("بازه ارسال ایجنت باید عددی صحیح بین ۲ تا ۶۰ ثانیه باشد."));
      return;
    }
    if (!Number.isFinite(sample) || sample < 1 || sample > 10) {
      setFormError(form, t("بازه نمونه‌برداری ترافیک باید بین ۱ تا ۱۰ ثانیه باشد."));
      return;
    }
    const res = await api('/settings', {
      method: 'PUT',
      body: { public_url: publicUrl, retention_days: retention, push_interval: push, sample_interval: sample },
    });
    state.settings = res;
    state.viewFormDirty = false;
    if (state.me) {
      state.me.public_url = res.public_url;
      state.me.retention_days = res.retention_days;
      state.me.push_interval = res.push_interval;
      state.me.sample_interval = res.sample_interval;
    }
    paint();
    toast(t("تنظیمات پنل ذخیره شد."), 'ok');
    refreshNow();
  }

  async function submitChangePassword(form) {
    setFormError(form, '');
    const current = fv(form, 'current_password');
    const next = fv(form, 'new_password');
    const confirm = fv(form, 'new_password2');
    if (!current) { setFormError(form, t("رمز عبور فعلی را وارد کنید.")); return; }
    if (next.length < 8) { setFormError(form, t("رمز عبور جدید باید حداقل ۸ کاراکتر باشد.")); return; }
    if (next !== confirm) { setFormError(form, t("تکرار رمز عبور جدید مطابقت ندارد.")); return; }
    await api('/auth/password', { method: 'POST', body: { current_password: current, new_password: next } });
    setFormError(form, '');
    form.reset();
    state.viewFormDirty = false;
    toast(t("رمز عبور با موفقیت تغییر کرد."), 'ok');
  }

  // ------------------------------------------------------------------ //
  // Action / form dispatch tables
  // ------------------------------------------------------------------ //

  const ACTIONS = {
    'logout': actLogout,
    'toggle-lang': () => toggleLang(),
    'refresh': () => refreshNow(),
    'open-add-server': actOpenAddServer,
    'close-modal': () => closeModal(),
    'confirm-ok': actConfirmOk,
    'copy': actCopy,
    'edit-server': actEditServer,
    're-enroll': actReenroll,
    'regen-install': actRegenInstall,
    'delete-server': actDeleteServer,
    'server-discover': actServerDiscover,
    'agent-update': actAgentUpdate,
    'open-shell': actOpenShell,
    'open-node-limits': actOpenNodeLimits,
    'expiry-preset': actExpiryPreset,
    'node-action': actNodeAction,
    'reset-traffic': actResetTraffic,
    'node-delete': actDeleteNode,
    'open-node-logs': actOpenNodeLogs,
    'node-logs-reload': actNodeLogsReload,
    'history-range': actHistoryRange,
    'goto-nodes': actGotoNodes,
    'nodes-clear-filters': actClearNodeFilters,
  };

  const FORMS = {
    'login': submitLogin,
    'setup': submitSetup,
    'create-server': submitCreateServer,
    'edit-server': submitEditServer,
    'shell-run': submitShellRun,
    'node-limits': submitNodeLimits,
    'settings': submitSettings,
    'change-password': submitChangePassword,
  };

  // ------------------------------------------------------------------ //
  // Global event delegation
  // ------------------------------------------------------------------ //

  document.addEventListener('click', (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;
    const backdrop = target.closest('.modal-backdrop');
    if (backdrop && target === backdrop) { closeModal(); return; }
    const el = target.closest('[data-action]');
    if (!el) return;
    const name = el.getAttribute('data-action');
    const handler = ACTIONS[name];
    if (!handler) return;
    if (el.tagName === 'A' || el.tagName === 'BUTTON') ev.preventDefault();
    if (el.disabled) return;
    try {
      const ret = handler(el, ev);
      if (ret && typeof ret.catch === 'function') ret.catch((err) => handleActionError(err));
    } catch (err) {
      handleActionError(err);
    }
  });

  document.addEventListener('submit', (ev) => {
    const form = ev.target;
    if (!(form instanceof HTMLFormElement)) return;
    const name = form.getAttribute('data-form');
    if (!name) return;
    ev.preventDefault();
    const handler = FORMS[name];
    if (!handler) return;
    const submitBtn = form.querySelector('button[type="submit"]');
    if (submitBtn && submitBtn.dataset.working === '1') return;
    if (submitBtn) { submitBtn.dataset.working = '1'; submitBtn.disabled = true; }
    Promise.resolve()
      .then(() => handler(form, ev))
      .catch((err) => {
        if (err && err.status === 401 && name !== 'login') { sessionExpired(); return; }
        setFormError(form, (err && err.message) || t("خطا در انجام عملیات"));
      })
      .finally(() => {
        if (submitBtn) { delete submitBtn.dataset.working; submitBtn.disabled = false; }
      });
  });

  function onFilterElement(el) {
    const key = el.getAttribute('data-filter');
    if (key in state.filters.nodes) {
      state.filters.nodes[key] = el.value;
      if (state.route.name === 'nodes' && !state.modalOpen) applyNodeFiltersLive();
    }
  }

  document.addEventListener('input', (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;
    const view = document.getElementById('view');
    const form = target.closest('form[data-form]');
    if (form && view && view.contains(form)) state.viewFormDirty = true;
    const el = target.closest('[data-filter]');
    if (el) onFilterElement(el);
  });

  document.addEventListener('change', (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;
    const logsSel = target.closest('[data-logs-lines]');
    if (logsSel) {
      const modal = logsSel.closest('.modal');
      const btn = modal ? modal.querySelector('[data-action="node-logs-reload"]') : null;
      if (btn) actNodeLogsReload(btn);
      return;
    }
    const el = target.closest('[data-filter]');
    if (el) onFilterElement(el);
  });

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && state.modalOpen) {
      ev.preventDefault();
      closeModal();
    }
  });

  window.addEventListener('hashchange', () => {
    if (state.user) navigate();
  });

  // ------------------------------------------------------------------ //
  // Shared view helpers
  // ------------------------------------------------------------------ //

  function loadingCard(text) {
    return `<div class="card"><div class="empty">
        <span class="spinner" style="margin:0 auto 10px"></span>
        <p style="margin-bottom:0">${esc(text || t("در حال بارگذاری…"))}</p>
      </div></div>`;
  }

  function errorCard(message, retry) {
    return t("<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">⚠️</div>\n        <h3>خطا در دریافت اطلاعات</h3>\n        <p>{0}</p>\n        {1}\n      </div></div>", esc(message || t("خطای نامشخص")), retry ? t("<button type=\"button\" class=\"btn btn-primary\" data-action=\"refresh\">{0} تلاش مجدد</button>", ico('refresh', 15)) : '');
  }

  function resCard(opts) {
    const hasPct = opts.pct !== null && opts.pct !== undefined && Number.isFinite(Number(opts.pct));
    return `<div class="res-card">
        <div class="r-head"><span class="r-label">${esc(opts.label)}</span></div>
        <div class="r-value">${opts.value}</div>
        ${hasPct ? `<div style="margin-top:7px">${bar(opts.pct, opts.tone || barTone(opts.pct), true)}</div>` : ''}
        ${opts.foot ? `<div class="r-foot">${opts.foot}</div>` : ''}
      </div>`;
  }

  function rangePills(scope, active) {
    const buttons = RANGE_OPTIONS.map((o) => (
      `<button type="button" class="${Number(active) === o.m ? 'active' : ''}" data-action="history-range" data-scope="${esc(scope)}" data-range="${o.m}">${esc(t(o.label))}</button>`
    )).join('');
    return t("<div class=\"range-pills\" role=\"group\" aria-label=\"بازه زمانی\">{0}</div>", buttons);
  }

  function policiesHtml(policies) {
    const keys = Object.keys(policies || {});
    if (!keys.length) {
      return t("<div class=\"muted text-sm\">هنوز نودی برای این سرور شناسایی نشده است؛ سیاست محدودیتی به ایجنت ارسال نمی‌شود.</div>");
    }
    const rows = keys.map((key) => {
      const p = policies[key] || {};
      const parts = [];
      if (p.limit_at_total !== null && p.limit_at_total !== undefined) {
        parts.push(t("سقف در شمارنده ایجنت: <b>{0}</b>", esc(fmtBytes(p.limit_at_total))));
      }
      if (p.expires_at !== null && p.expires_at !== undefined) {
        parts.push(t("انقضا: <b>{0}</b>", esc(fmtDateTime(p.expires_at))));
      }
      let desc;
      if (!p.enabled) desc = t("<span class=\"muted\">اعمال خودکار خاموش</span>");
      else if (!parts.length) desc = t("<span class=\"muted\">بدون سقف و بدون محدودیت زمانی</span>");
      else desc = parts.join(' · ');
      return `<tr><td><span class="mono">${esc(key)}</span></td><td>${desc}</td></tr>`;
    }).join('');
    return t("<div class=\"table-wrap\"><table class=\"tbl\"><thead><tr><th>نود (node_key)</th><th>سیاست ارسالی به ایجنت</th></tr></thead><tbody>{0}</tbody></table></div>", rows);
  }

  function renderServerResources(s, compact) {
    const has = (v) => v !== null && v !== undefined && !Number.isNaN(Number(v));
    const cpu = has(s.cpu_pct) ? Number(s.cpu_pct) : null;
    const memPct = has(s.mem_pct) ? Number(s.mem_pct) : null;
    const swapPct = has(s.swap_pct) ? Number(s.swap_pct) : null;
    const diskPct = has(s.disk_pct) ? Number(s.disk_pct) : null;
    const dataPct = has(s.data_disk_pct) ? Number(s.data_disk_pct) : null;
    const noData = cpu === null && memPct === null && diskPct === null && !has(s.mem_used) && !has(s.load1);
    if (noData) {
      return t("<div class=\"muted text-sm\">هنوز آماری از منابع سرور دریافت نشده است.{0}</div>", s.status === 'pending' ? t(" پس از اجرای دستور نصب و اتصال ایجنت، وضعیت منابع نمایش داده می‌شود.") : '');
    }
    if (compact) {
      const mini = (label, pct, text) => `<div class="mini-metric">
          <div class="row"><span>${esc(label)}</span><b>${esc(text)}</b></div>
          ${bar(pct === null ? 0 : pct, barTone(pct), true)}
        </div>`;
      return `<div class="metrics">
          ${mini('CPU', cpu, cpu === null ? '—' : fmtPct(cpu))}
          ${mini('RAM', memPct, memPct === null ? '—' : fmtPct(memPct))}
          ${mini(t("دیسک /"), diskPct, diskPct === null ? '—' : fmtPct(diskPct))}
        </div>`;
    }
    const cards = [];
    cards.push(resCard({
      label: t("پردازنده (CPU)"),
      value: cpu === null ? '—' : `${esc(fmtPct(cpu))}${has(s.cores) ? tn(s.cores, " <small>· {0} هسته</small>", esc(fmtNum(s.cores))) : ''}`,
      pct: cpu,
      tone: barTone(cpu),
      foot: has(s.load1) ? t("<span>بار ۱ دقیقه: {0}</span><span>۵ دقیقه: {1}</span>", esc(fmtNum(s.load1, 2)), esc(fmtNum(s.load5, 2))) : '',
    }));
    cards.push(resCard({
      label: t("حافظه (RAM)"),
      value: has(s.mem_used) && has(s.mem_total) ? `${esc(fmtBytes(s.mem_used))} <small>/ ${esc(fmtBytes(s.mem_total))}</small>` : '—',
      pct: memPct,
      tone: barTone(memPct),
      foot: memPct === null ? '' : t("<span>{0} مصرف‌شده</span>{1}", esc(fmtPct(memPct)), has(s.mem_total) ? t("<span>کل: {0}</span>", esc(fmtBytes(s.mem_total))) : ''),
    }));
    cards.push(resCard({
      label: 'Swap',
      value: has(s.swap_used) && has(s.swap_total) ? `${esc(fmtBytes(s.swap_used))} <small>/ ${esc(fmtBytes(s.swap_total))}</small>` : '—',
      pct: swapPct,
      tone: barTone(swapPct),
      foot: swapPct === null ? `<span>${!has(s.swap_total) || Number(s.swap_total) === 0 ? t("Swap تعریف نشده است") : ''}</span>` : t("<span>{0} مصرف‌شده</span>", esc(fmtPct(swapPct))),
    }));
    cards.push(resCard({
      label: t("دیسک /"),
      value: has(s.disk_used) && has(s.disk_total) ? `${esc(fmtBytes(s.disk_used))} <small>/ ${esc(fmtBytes(s.disk_total))}</small>` : '—',
      pct: diskPct,
      tone: barTone(diskPct),
      foot: diskPct === null ? '' : t("<span>{0} مصرف‌شده</span><span>{1} آزاد</span>", esc(fmtPct(diskPct)), esc(fmtBytes(Math.max(0, s.disk_total - s.disk_used)))),
    }));
    cards.push(resCard({
      label: t("دیسک داده (/var/lib)"),
      value: has(s.data_disk_used) && has(s.data_disk_total) ? `${esc(fmtBytes(s.data_disk_used))} <small>/ ${esc(fmtBytes(s.data_disk_total))}</small>` : '—',
      pct: dataPct,
      tone: barTone(dataPct),
      foot: dataPct === null ? '' : t("<span>{0} مصرف‌شده</span><span>{1} آزاد</span>", esc(fmtPct(dataPct)), esc(fmtBytes(Math.max(0, s.data_disk_total - s.data_disk_used)))),
    }));
    const rxRate = has(s.net_rx_rate) ? Number(s.net_rx_rate) : 0;
    const txRate = has(s.net_tx_rate) ? Number(s.net_tx_rate) : 0;
    cards.push(resCard({
      label: t("شبکه سرور"),
      value: `<span style="color:#9fd8ff">↓ ${esc(fmtRate(rxRate))}</span> <small>·</small> <span style="color:#ffe09a">↑ ${esc(fmtRate(txRate))}</span>`,
      pct: null,
      foot: t("<span>دریافت کل: {0}</span><span>ارسال کل: {1}</span>", esc(fmtBytes(s.net_rx_total || 0)), esc(fmtBytes(s.net_tx_total || 0))),
    }));
    cards.push(resCard({
      label: t("بار و آپ‌تایم"),
      value: has(s.load1)
        ? t("بار {0} <small>· آپ‌تایم {1}</small>", esc(fmtNum(s.load1, 2)), esc(fmtUptime(s.uptime)))
        : (has(s.uptime) ? t("<small>آپ‌تایم</small> {0}", esc(fmtUptime(s.uptime))) : '—'),
      pct: null,
      foot: has(s.load1) ? t("<span>۱ دقیقه: {0}</span><span>۵ دقیقه: {1}</span><span>۱۵ دقیقه: {2}</span>", esc(fmtNum(s.load1, 2)), esc(fmtNum(s.load5, 2)), esc(fmtNum(s.load15, 2))) : '',
    }));
    return `<div class="res-grid">${cards.join('')}</div>`;
  }

  function emptyServersCard(first) {
    return t("<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🖥️</div>\n        <h3>{0}</h3>\n        <p>برای شروع، یک سرور بسازید و دستور نصب یک‌خطی را روی سرور مقصد (محل نصب PasarGuard یا Rebecca) با دسترسی root اجرا کنید. ایجنت فقط از سمت سرور به پنل متصل می‌شود و نیازی به باز کردن پورت ورودی روی سرور مقصد نیست.</p>\n        <button type=\"button\" class=\"btn btn-primary\" data-action=\"open-add-server\">{1} افزودن سرور</button>\n      </div></div>", first ? t("هنوز سروری ثبت نشده است") : t("سروری ثبت نشده است"), ico('plus', 14));
  }

  // ------------------------------------------------------------------ //
  // View dispatcher
  // ------------------------------------------------------------------ //

  function renderView() {
    const route = state.route;
    if (route.name === 'server') return renderServerDetail();
    if (route.name === 'node') return renderNodeDetail();
    if (route.name === 'notfound') return renderNotFound();
    if (!state.overview) {
      if (state.loadError && !state.loading) return errorCard(state.loadError, true);
      return loadingCard(t("در حال دریافت اطلاعات از پنل…"));
    }
    switch (route.name) {
      case 'dashboard': return renderDashboard();
      case 'servers': return renderServersView();
      case 'nodes': return renderNodesView();
      case 'activity': return renderActivityView();
      case 'settings': return renderSettingsView();
      default: return renderNotFound();
    }
  }

  // ------------------------------------------------------------------ //
  // Dashboard
  // ------------------------------------------------------------------ //

  function renderDashboard() {
    const ov = state.overview;
    const st = ov.stats || {};
    const servers = ov.servers || [];
    const nodes = ov.nodes || [];
    const limited = Number(st.nodes_limited || 0);
    const missing = Number(st.nodes_missing || 0);
    const offline = Number(st.servers_offline || 0);
    const pendingSrv = Number(st.servers_pending || 0);
    const attn = limited + missing + offline + pendingSrv;
    const issues = [];
    if (limited) issues.push(tn(limited, "{0} نود محدودشده", fmtNum(limited)));
    if (missing) issues.push(tn(missing, "{0} نود پیدا نشد", fmtNum(missing)));
    if (offline) issues.push(tn(offline, "{0} سرور آفلاین", fmtNum(offline)));
    if (pendingSrv) issues.push(tn(pendingSrv, "{0} سرور در انتظار اتصال", fmtNum(pendingSrv)));
    const nodeFoot = [
      t("در حال اجرا: {0}", fmtNum(st.nodes_running || 0)),
      t("متوقف: {0}", fmtNum(st.nodes_stopped || 0)),
      missing ? t("پیدا نشد: {0}", fmtNum(missing)) : '',
      limited ? t("محدودشده: {0}", fmtNum(limited)) : '',
    ].filter(Boolean).join(' · ');
    const statsHtml = t("<div class=\"grid grid-stats\">\n        <div class=\"stat blue\"><span class=\"glow\"></span>\n          <div class=\"label\">{0} سرورها</div>\n          <div class=\"value\">{1}</div>\n          <div class=\"foot\">{2}</div>\n        </div>\n        <div class=\"stat teal\"><span class=\"glow\"></span>\n          <div class=\"label\">{3} نودها</div>\n          <div class=\"value\">{4}</div>\n          <div class=\"foot\">{5}</div>\n        </div>\n        <div class=\"stat violet\"><span class=\"glow\"></span>\n          <div class=\"label\">{6} ترافیک مصرفی</div>\n          <div class=\"value\">{7}</div>\n          <div class=\"foot\">نرخ لحظه‌ای: {8}</div>\n        </div>\n        <div class=\"stat {9}\"><span class=\"glow\"></span>\n          <div class=\"label\">{10} نیازمند توجه</div>\n          <div class=\"value\">{11}</div>\n          <div class=\"foot\">{12}</div>\n          {13}\n        </div>\n      </div>", ico('server', 14), fmtNum(st.servers_total || 0), Number(st.servers_total || 0) ? t("{0} آنلاین · {1} آفلاین{2}", fmtNum(st.servers_online || 0), fmtNum(offline), pendingSrv ? t(" · {0} در انتظار اتصال", fmtNum(pendingSrv)) : '') : t("هنوز سروری اضافه نشده است"), ico('nodes', 14), fmtNum(st.nodes_total || 0), Number(st.nodes_total || 0) ? nodeFoot : t("پس از اتصال ایجنت، نودها شناسایی می‌شوند"), ico('bolt', 14), esc(fmtBytes(st.traffic_used || 0)), esc(fmtRate(st.traffic_rate || 0)), attn ? 'amber' : 'teal', ico(attn ? 'bolt' : 'shield', 14), fmtNum(attn), attn ? issues.join(' · ') : t("همه سرورها و نودها عادی هستند"), limited ? t("<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"goto-nodes\" data-status=\"limited\" style=\"margin-top:8px\">مشاهده نودهای محدودشده</button>") : '');

    const shownNodes = nodes.slice(0, 8);
    const moreNodes = nodes.length - shownNodes.length;
    const serversSection = t("<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} سرورها <span class=\"sub\">{1}</span></h2>\n          <div class=\"flex\" style=\"gap:6px\">\n            {2}\n            <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{3} افزودن سرور</button>\n          </div>\n        </div>\n        {4}\n      </div>", ico('server', 16), servers.length ? tn(servers.length, "{0} سرور · {1} آنلاین", fmtNum(servers.length), fmtNum(st.servers_online || 0)) : '', servers.length ? t("<a class=\"btn btn-sm btn-ghost\" href=\"#/servers\">مشاهده همه</a>") : '', ico('plus', 13), servers.length ? `<div class="grid grid-servers">${servers.map(renderServerCard).join('')}</div>` : emptyServersCard(true));

    const nodesSection = t("<div class=\"section\">\n        <div class=\"section-head\">\n          <h2>{0} نودها <span class=\"sub\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n        {4}\n      </div>", ico('nodes', 16), nodes.length ? tn(nodes.length, "{0} نود", fmtNum(nodes.length)) : '', nodes.length ? t("<a class=\"btn btn-sm btn-ghost\" href=\"#/nodes\">مشاهده همه</a>") : '', renderNodesTable(shownNodes, { full: false }), moreNodes > 0 ? tn(moreNodes, "<div class=\"muted text-sm mt-1\">و {0} نود دیگر — <a href=\"#/nodes\" style=\"color:var(--blue)\">مشاهده همه نودها</a></div>", fmtNum(moreNodes)) : '');

    return `${statsHtml}${serversSection}${nodesSection}`;
  }

  // ------------------------------------------------------------------ //
  // Server card / servers list
  // ------------------------------------------------------------------ //

  function renderServerCard(s) {
    const st = serverStatusInfo(s.status);
    const n = s.nodes || { total: 0, running: 0, stopped: 0, limited: 0, missing: 0 };
    const id = Number(s.id);
    const meta = [s.ip, s.hostname, s.os_name].filter(Boolean).map((x) => esc(x)).join(' · ');
    const banners = [];
    if (s.status === 'pending') {
      banners.push(t("<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>هنوز ایجنت این سرور متصل نشده است؛ دستور نصب را روی سرور اجرا کنید.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} نمایش دستور نصب</button></div></div></div>", id, ico('key', 12)));
    } else if (s.status === 'offline') {
      banners.push(t("<div class=\"banner bad\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>ارتباط ایجنت قطع شده است{0}. اتصال شبکه و سرویس <span class=\"mono\">nodeguard-agent</span> را روی سرور بررسی کنید.</div></div>", s.last_seen ? t(" (آخرین اتصال: {0})", esc(fmtAgo(s.last_seen))) : ''));
    }
    const chips = [
      t("<span class=\"chip\">نودها: <b>{0}</b></span>", esc(fmtNum(n.total))),
      t("<span class=\"chip\">در حال اجرا: <b>{0}</b></span>", esc(fmtNum(n.running))),
      n.limited ? t("<span class=\"chip\">محدودشده: <b>{0}</b></span>", esc(fmtNum(n.limited))) : '',
      n.missing ? t("<span class=\"chip\">پیدا نشد: <b>{0}</b></span>", esc(fmtNum(n.missing))) : '',
      t("<span class=\"chip\">ترافیک مصرفی: <b>{0}</b></span>", esc(fmtBytes(s.traffic_used || 0))),
    ].filter(Boolean).join('');
    return t("<div class=\"card server-card\">\n        <div class=\"head\">\n          <div style=\"min-width:0\">\n            <a class=\"name\" href=\"#/servers/{0}\" style=\"color:var(--text)\">{1}</a>\n            <div class=\"meta\">{2}</div>\n          </div>\n          {3}\n        </div>\n        {4}\n        <div class=\"chips\">{5}</div>\n        {6}\n        <div class=\"foot\">\n          <span class=\"muted text-sm\">{7}</span>\n          <span class=\"flex\" style=\"gap:6px\">\n            <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"edit-server\" data-server-id=\"{8}\">{9} ویرایش</button>\n            <a class=\"btn btn-xs\" href=\"#/servers/{10}\">جزئیات و کنترل</a>\n          </span>\n        </div>\n      </div>", id, esc(s.name), meta || t("بدون اطلاعات سرور"), pill(st.text, st.tone), banners.join(''), chips, renderServerResources(s, true), s.last_seen ? t("آخرین اتصال: {0}", esc(fmtAgo(s.last_seen))) : t("هنوز متصل نشده"), id, ico('edit', 12), id);
  }

  function renderServersView() {
    const servers = (state.overview && state.overview.servers) || [];
    const online = servers.filter((s) => s.status === 'online').length;
    const head = t("<div class=\"section-head\">\n        <h2>{0} سرورهای متصل <span class=\"sub\">{1}</span></h2>\n        <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-add-server\">{2} افزودن سرور</button>\n      </div>", ico('server', 16), servers.length ? tn(servers.length, "{0} سرور · {1} آنلاین", fmtNum(servers.length), fmtNum(online)) : '', ico('plus', 13));
    if (!servers.length) return `${head}${emptyServersCard(true)}`;
    return `${head}<div class="grid grid-servers">${servers.map(renderServerCard).join('')}</div>`;
  }

  // ------------------------------------------------------------------ //
  // Charts for detail pages
  // ------------------------------------------------------------------ //

  function chartBlock(title, chartHtml) {
    return `<div class="chart-box" style="margin-top:14px">
        <div class="field-label" style="margin-bottom:4px">${esc(title)}</div>
        ${chartHtml}
      </div>`;
  }

  function pickSeries(points, field, extra) {
    const out = [];
    for (const p of (points || [])) {
      if (!p) continue;
      const v = p[field];
      if (v === null || v === undefined || !Number.isFinite(Number(v))) continue;
      if (extra && !extra(p)) continue;
      out.push({ t: Number(p.ts), v: Number(v) });
    }
    return out;
  }

  function renderServerCharts() {
    const h = state.history.server;
    if (h === null || h === undefined) return t("<div class=\"chart-empty\">در حال دریافت تاریخچه…</div>");
    const pts = h.points || [];
    if (!pts.length) return t("<div class=\"chart-empty\">در این بازه داده‌ای ثبت نشده است. پس از چند دقیقه اتصال ایجنت، نمودارها نمایش داده می‌شوند.</div>");
    const pctFmt = (v) => `${Math.round(v)}%`;
    const cpu = buildChart([{ label: 'CPU', color: '#22d3a6', points: pickSeries(pts, 'cpu') }], { yMax: 100, format: pctFmt });
    const mem = buildChart([{ label: 'RAM', color: '#38bdf8', points: pickSeries(pts, 'mem_pct') }], { yMax: 100, format: pctFmt });
    const net = buildChart([
      { label: t("دریافت"), color: '#38bdf8', points: pickSeries(pts, 'net_rx_rate') },
      { label: t("ارسال"), color: '#f59e0b', points: pickSeries(pts, 'net_tx_rate') },
    ], { format: (v) => fmtRate(v) });
    return `${chartBlock(t("مصرف CPU (درصد)"), cpu)}${chartBlock(t("مصرف حافظه (درصد)"), mem)}${chartBlock(t("ترافیک شبکه سرور (بایت بر ثانیه)"), net)}`;
  }

  function renderNodeCharts() {
    const h = state.history.node;
    if (h === null || h === undefined) return t("<div class=\"chart-empty\">در حال دریافت تاریخچه…</div>");
    const pts = h.points || [];
    if (!pts.length) return t("<div class=\"chart-empty\">در این بازه داده‌ای ثبت نشده است. پس از چند دقیقه اتصال ایجنت، نمودارها نمایش داده می‌شوند.</div>");
    const rate = buildChart([
      { label: t("نرخ ترافیک"), color: '#22d3a6', points: pickSeries(pts, 'traffic_rate') },
    ], { format: (v) => fmtRate(v) });
    const cpu = buildChart([
      { label: 'CPU', color: '#38bdf8', points: pickSeries(pts, 'cpu_pct') },
    ], { format: (v) => `${Number(v).toFixed(Math.abs(v) >= 10 ? 0 : 1)}%` });
    const mem = buildChart([
      { label: t("حافظه"), color: '#a78bfa', points: pickSeries(pts, 'mem_bytes') },
    ], { format: (v) => fmtBytes(v) });
    const used = buildChart([
      { label: t("مصرف تجمعی"), color: '#f59e0b', points: pickSeries(pts, 'traffic_used', (p) => Number(p.traffic_ok) > 0.5) },
    ], { format: (v) => fmtBytes(v) });
    return `${chartBlock(t("نرخ ترافیک (بایت بر ثانیه)"), rate)}${chartBlock(t("مصرف CPU (درصد از یک هسته)"), cpu)}${chartBlock(t("حافظه مصرفی"), mem)}${chartBlock(t("ترافیک مصرفی تجمعی"), used)}`;
  }

  function kvItem(label, valueHtml) {
    return `<div class="item"><div class="k">${esc(label)}</div><div class="v">${valueHtml}</div></div>`;
  }

  // ------------------------------------------------------------------ //
  // Server detail
  // ------------------------------------------------------------------ //

  function renderServerDetail() {
    const back = t("<a class=\"back-link\" href=\"#/servers\">→ بازگشت به سرورها</a>");
    if (state.detailError && !state.serverDetail) {
      return t("{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>سرور پیدا نشد</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/servers\">بازگشت به فهرست سرورها</a>\n        </div></div>", back, esc(state.detailError));
    }
    const d = state.serverDetail;
    if (!d || !d.server) return `${back}${loadingCard(t("در حال دریافت اطلاعات سرور…"))}`;
    const s = d.server;
    const id = Number(s.id);
    const st = serverStatusInfo(s.status);
    const online = s.status === 'online';
    const pending = s.status === 'pending';
    const nodes = d.nodes || [];

    const head = t("<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n          </div>\n          <div class=\"sub\">{3}</div>\n        </div>\n        <div class=\"detail-actions\">\n          {4}\n          {5}\n          {6}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"re-enroll\" data-server-id=\"{7}\">{8} {9}</button>\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"edit-server\" data-server-id=\"{10}\">{11} ویرایش</button>\n          <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"delete-server\" data-server-id=\"{12}\">{13} حذف</button>\n        </div>\n      </div>", esc(s.name), pill(st.text, st.tone), s.agent_version ? t("<span class=\"pill pill-muted\">{0} ایجنت {1}</span>", ico('terminal', 12), esc(s.agent_version)) : '', [s.ip, s.hostname, s.os_name].filter(Boolean).map((x) => esc(x)).join(' · ') || t("بدون اطلاعات سرور"), online ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد نودها</button>", id, ico('refresh', 13)) : '', online ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-shell\" data-server-id=\"{0}\">{1} ترمینال شل</button>", id, ico('terminal', 13)) : '', online ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"agent-update\" data-server-id=\"{0}\">{1} به‌روزرسانی ایجنت</button>", id, ico('upload', 13)) : '', id, ico('key', 13), pending ? t("دستور نصب") : t("توکن نصب جدید"), id, ico('edit', 13), id, ico('trash', 13));

    const banners = [];
    if (pending) {
      banners.push(t("<div class=\"banner warn\"><span class=\"b-ico\">!</span><div><b>ایجنت این سرور هنوز متصل نشده است.</b> دستور نصب یک‌خطی را روی سرور مقصد (همان سروری که PasarGuard یا Rebecca روی آن نصب است) با دسترسی root اجرا کنید. پس از اجرا، ایجنت وضعیت سرور و نودها را به پنل می‌فرستد و نودها به‌صورت خودکار شناسایی می‌شوند.\n          <div class=\"mt-1\"><button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"re-enroll\" data-server-id=\"{0}\">{1} نمایش دستور نصب</button></div></div></div>", id, ico('key', 12)));
    } else if (s.status === 'offline') {
      banners.push(t("<div class=\"banner bad\"><span class=\"b-ico\">!</span><div><b>ارتباط ایجنت این سرور قطع شده است.</b>{0} تا زمانی که ایجنت دوباره متصل نشود، وضعیت نودها به‌روزرسانی نمی‌شود و کنترل نودها، ترمینال شل، لاگ‌ها و اسکن نودها در دسترس نیست. اتصال شبکه سرور و سرویس <span class=\"mono\">nodeguard-agent</span> را بررسی کنید.</div></div>", s.last_seen ? t(" آخرین اتصال: {0} ({1}).", esc(fmtDateTime(s.last_seen)), esc(fmtAgo(s.last_seen))) : ''));
    }

    const resCardHtml = t("<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} منابع سرور</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n      </div>", ico('server', 16), s.last_seen ? t("آخرین به‌روزرسانی: {0}", esc(fmtAgo(s.last_seen))) : t("هنوز داده‌ای دریافت نشده"), renderServerResources(s, false));

    const histCardHtml = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} مصارف تاریخی سرور</h2>{1}</div>\n        {2}\n      </div>", ico('activity', 16), rangePills('server', state.historyRange.server), renderServerCharts());

    const nodesEmpty = t("<div class=\"empty\">\n        <div class=\"e-ico\">📦</div>\n        <h3>نودی برای این سرور شناسایی نشده است</h3>\n        <p>{0}</p>\n        {1}\n      </div>", pending
          ? t("پس از اتصال ایجنت، نودهای PasarGuard (داکر) و Rebecca (باینری systemd یا داکر) به‌صورت خودکار شناسایی می‌شوند.")
          : (online ? t("اگر روی این سرور PasarGuard یا Rebecca نصب است، «اسکن مجدد نودها» را بزنید.") : t("پس از اتصال مجدد ایجنت، نودها به‌صورت خودکار شناسایی می‌شوند.")), online ? t("<button type=\"button\" class=\"btn btn-primary\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد نودها</button>", id, ico('refresh', 13)) : '');
    const nodesCard = t("<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} نودهای این سرور <span class=\"hint\">{1}</span></h2>\n          {2}\n        </div>\n        {3}\n      </div>", ico('nodes', 16), nodes.length ? tn(nodes.length, "{0} نود", fmtNum(nodes.length)) : '', online && nodes.length ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"server-discover\" data-server-id=\"{0}\">{1} اسکن مجدد</button>", id, ico('refresh', 13)) : '', nodes.length ? renderNodesTable(nodes, { full: true, hideServer: true }) : nodesEmpty);

    const muted = '<span class="muted">—</span>';
    const infoCard = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} اطلاعات سرور</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n      </div>", ico('server', 16), kvItem(t("نام سرور"), esc(s.name)), kvItem(t("یادداشت"), s.notes ? esc(s.notes) : muted), kvItem(t("آدرس IP"), s.ip ? `<span class="mono">${esc(s.ip)}</span>` : muted), kvItem(t("نام میزبان"), s.hostname ? `<span class="mono">${esc(s.hostname)}</span>` : muted), kvItem(t("سیستم‌عامل"), s.os_name ? esc(s.os_name) : muted), kvItem(t("کرنل"), s.kernel ? `<span class="mono">${esc(s.kernel)}</span>` : muted), kvItem(t("معماری"), s.arch ? `<span class="mono">${esc(s.arch)}</span>` : muted), kvItem(t("نسخه ایجنت"), s.agent_version ? `<span class="mono">${esc(s.agent_version)}</span>` : muted), kvItem(t("بازه ارسال ایجنت"), t("{0} ثانیه", esc(fmtNum(s.push_interval || 0)))), kvItem(t("آخرین اتصال"), s.last_seen ? `${esc(fmtDateTime(s.last_seen))} <span class="muted">(${esc(fmtAgo(s.last_seen))})</span>` : t("<span class=\"muted\">هنوز متصل نشده</span>")), kvItem(t("زمان ثبت در پنل"), esc(fmtDateTime(s.created_at))), kvItem(t("شناسه سرور"), `#${esc(id)}`));

    const polCard = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} سیاست‌های محدودیت ارسالی به ایجنت</h2><span class=\"hint\">در پاسخ هر heartbeat ارسال می‌شود</span></div>\n        {1}\n      </div>", ico('shield', 16), policiesHtml(d.policies));

    return `${back}${head}${banners.join('')}${resCardHtml}${histCardHtml}${nodesCard}${infoCard}${polCard}`;
  }

  // ------------------------------------------------------------------ //
  // Nodes table / nodes list with filters
  // ------------------------------------------------------------------ //

  function nodeActionButtons(n) {
    const id = Number(n.id);
    const running = Boolean(n.present) && n.state === 'running';
    const overLimit = Boolean(n.enforce) && (n.limit_state === 'exceeded' || n.limit_state === 'expired');
    const parts = [];
    if (n.present) {
      if (running) {
        parts.push(t("<button type=\"button\" class=\"btn btn-xs\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\" title=\"ری‌استارت نود\">{1} ری‌استارت</button>", id, ico('restart', 12)));
        parts.push(t("<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{0}\" title=\"توقف نود\">{1} توقف</button>", id, ico('stop', 12)));
      } else if (!overLimit) {
        parts.push(t("<button type=\"button\" class=\"btn btn-xs btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\" title=\"روشن‌کردن نود\">{1} روشن</button>", id, ico('play', 12)));
      }
      parts.push(t("<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-logs\" data-node-id=\"{0}\" title=\"مشاهده لاگ‌ها\">{1} لاگ</button>", id, ico('logs', 12)));
    }
    parts.push(t("<button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\" title=\"محدودیت ترافیک و زمان\">{1} محدودیت</button>", id, ico('shield', 12)));
    parts.push(t("<button type=\"button\" class=\"btn btn-xs btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\" title=\"حذف نود\">{1} حذف</button>", id, ico('trash', 12)));
    return `<div class="flex" style="gap:5px;flex-wrap:nowrap">${parts.join('')}</div>`;
  }

  function renderNodeRow(n, opts = {}) {
    const full = Boolean(opts.full);
    const hideServer = Boolean(opts.hideServer);
    const id = Number(n.id);
    const si = nodeStateInfo(n);
    const sub = n.auto_stopped ? limitReasonLabel(n.stop_reason) : (!n.present ? t("در آخرین اسکن دیده نشد") : '');
    const cells = [];

    cells.push(`<td class="cell-primary">
        <div class="cell-main"><a href="#/nodes/${id}" style="color:var(--text)">${esc(n.display_name || n.name || n.node_key)}</a>${kindBadge(n.kind)}</div>
        <div class="cell-sub"><span class="mono">${esc(n.node_key)}</span>${n.alias && n.name ? ` · ${esc(n.name)}` : ''}</div>
      </td>`);

    if (!hideServer) {
      const srvSub = n.server_status && n.server_status !== 'online' ? serverStatusInfo(n.server_status).text : '';
      cells.push(`<td data-label="${esc(t("سرور"))}">
          <a href="#/servers/${Number(n.server_id)}" style="color:var(--text-2)">${esc(n.server_name || `#${n.server_id}`)}</a>
          ${srvSub ? `<div class="cell-sub">${esc(srvSub)}</div>` : ''}
        </td>`);
    }

    cells.push(`<td data-label="${esc(t("وضعیت"))}">${pill(si.text, si.tone)}${sub ? `<div class="cell-sub">${esc(sub)}</div>` : ''}</td>`);

    const used = n.traffic_ok ? Number(n.traffic_used || 0) : null;
    const limit = Number(n.limit_bytes || 0);
    if (used === null) {
      cells.push(t("<td data-label=\"ترافیک مصرفی\"><span class=\"muted\">—</span><div class=\"cell-sub\">داده ترافیک دریافت نشده</div></td>"));
    } else if (limit > 0) {
      const rawPct = (100 * used) / limit;
      const width = Math.max(0, Math.min(100, rawPct));
      const tone = rawPct >= 90 ? 'bad' : (rawPct >= 70 ? 'warn' : 'ok');
      const remaining = n.remaining_bytes === null || n.remaining_bytes === undefined ? Math.max(0, limit - used) : Number(n.remaining_bytes);
      cells.push(t("<td data-label=\"ترافیک مصرفی\" style=\"min-width:165px\">\n          <div class=\"cell-num\">{0} <span class=\"muted\">/ {1}</span></div>\n          <div class=\"mt-1\">{2}</div>\n          <div class=\"cell-sub\">{3} از سقف{4}</div>\n        </td>", esc(fmtBytes(used)), esc(fmtBytes(limit)), bar(width, tone, true), esc(fmtPct(rawPct)), remaining > 0 ? t(" · باقی: {0}", esc(fmtBytes(remaining))) : t(" · سقف تمام شده")));
    } else {
      cells.push(t("<td data-label=\"ترافیک مصرفی\" style=\"min-width:120px\">\n          <div class=\"cell-num\">{0}</div>\n          <div class=\"cell-sub\">بدون سقف ترافیک</div>\n        </td>", esc(fmtBytes(used))));
    }

    if (full) {
      cells.push(`<td class="cell-num" data-label="${esc(t("نرخ لحظه‌ای"))}">${n.traffic_ok ? esc(fmtRate(n.traffic_rate || 0)) : '<span class="muted">—</span>'}</td>`);
      const cpuTxt = n.cpu_pct === null || n.cpu_pct === undefined ? '—' : fmtPct(n.cpu_pct);
      const memTxt = n.mem_bytes === null || n.mem_bytes === undefined ? '—' : fmtBytes(n.mem_bytes);
      const pidsTxt = n.pids === null || n.pids === undefined ? '' : ` · ${fmtNum(n.pids)} PID`;
      cells.push(`<td class="cell-num" data-label="${esc(t("منابع"))}"><div>CPU ${esc(cpuTxt)}</div><div class="cell-sub">RAM ${esc(memTxt)}${esc(pidsTxt)}</div></td>`);
    }

    if (!n.expires_at) {
      cells.push(t("<td data-label=\"انقضا\"><span class=\"muted\">بدون محدودیت زمانی</span></td>"));
    } else {
      const expired = n.expires_in !== null && n.expires_in !== undefined && Number(n.expires_in) <= 0;
      cells.push(`<td data-label="${esc(t("انقضا"))}"><div class="cell-num"${expired ? ' style="color:#ffb4b4"' : ''}>${esc(fmtRemaining(n.expires_in))}</div><div class="cell-sub">${esc(fmtDateTime(n.expires_at))}</div></td>`);
    }

    if (full) {
      cells.push(`<td class="actions">${nodeActionButtons(n)}</td>`);
    } else {
      cells.push(t("<td class=\"actions\"><div class=\"flex\" style=\"gap:5px;flex-wrap:nowrap\">\n          <button type=\"button\" class=\"btn btn-xs btn-ghost\" data-action=\"open-node-limits\" data-node-id=\"{0}\">{1} محدودیت</button>\n          <a class=\"btn btn-xs btn-ghost\" href=\"#/nodes/{2}\">جزئیات</a>\n        </div></td>", id, ico('shield', 12), id));
    }
    return `<tr>${cells.join('')}</tr>`;
  }

  function renderNodesTable(nodes, opts = {}) {
    const full = Boolean(opts.full);
    const hideServer = Boolean(opts.hideServer);
    const list = nodes || [];
    if (!list.length) {
      return `<div class="card"><div class="empty">
          <div class="e-ico">📡</div>
          <h3>${esc(opts.emptyTitle || t("هنوز نودی شناسایی نشده است"))}</h3>
          <p>${opts.emptyText || t("پس از اتصال ایجنت یک سرور و نصب PasarGuard (داکر) یا Rebecca (باینری systemd یا داکر) روی آن، نودها به‌صورت خودکار در اینجا نمایش داده می‌شوند.")}</p>
          ${opts.emptyAction || ''}
        </div></div>`;
    }
    const cols = [t("نود")];
    if (!hideServer) cols.push(t("سرور"));
    cols.push(t("وضعیت"), t("ترافیک مصرفی"));
    if (full) cols.push(t("نرخ لحظه‌ای"), t("منابع"));
    cols.push(t("انقضا"), t("عملیات"));
    const minWidth = full ? (hideServer ? 900 : 1060) : 760;
    const head = cols.map((c) => `<th>${esc(c)}</th>`).join('');
    const body = list.map((n) => renderNodeRow(n, opts)).join('');
    return `<div class="table-wrap"><table class="tbl" style="min-width:${minWidth}px"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function nodesCountText(count, total) {
    if (!total) return '';
    if (count === total) return tn(total, "{0} نود", fmtNum(total));
    return t("نمایش {0} از {1} نود", fmtNum(count), fmtNum(total));
  }

  function renderNodesBody(nodes, all) {
    const total = (all || []).length;
    if (!total) {
      return renderNodesTable([], { emptyAction: t("<a class=\"btn btn-sm\" href=\"#/servers\">مشاهده سرورها</a>") });
    }
    if (!(nodes || []).length) {
      return t("<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div>\n          <h3>نودی با این فیلترها پیدا نشد</h3>\n          <p>فیلترها را تغییر دهید یا پاک کنید تا همه نودها نمایش داده شوند.</p>\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"nodes-clear-filters\">{0} پاک‌کردن فیلترها</button>\n        </div></div>", ico('x', 13));
    }
    return renderNodesTable(nodes, { full: true });
  }

  function applyNodeFiltersLive() {
    if (!state.overview) return;
    const all = state.overview.nodes || [];
    const nodes = filteredNodes();
    const wrap = document.getElementById('nodes-table-wrap');
    if (wrap) wrap.innerHTML = renderNodesBody(nodes, all);
    const count = document.getElementById('nodes-result-count');
    if (count) count.textContent = nodesCountText(nodes.length, all.length);
    const clearBtn = document.getElementById('nodes-clear-btn');
    if (clearBtn) clearBtn.style.display = activeNodeFilter() ? '' : 'none';
  }

  function renderNodesView() {
    const all = (state.overview && state.overview.nodes) || [];
    const servers = (state.overview && state.overview.servers) || [];
    const f = state.filters.nodes;
    const nodes = filteredNodes();
    const active = activeNodeFilter();
    const serverOpts = servers.map((s) => {
      const status = s.status === 'online' ? '' : ` (${serverStatusInfo(s.status).text})`;
      return `<option value="${Number(s.id)}"${String(f.server) === String(s.id) ? ' selected' : ''}>${esc(s.name)}${esc(status)}</option>`;
    }).join('');
    const kindOpts = [
      ['', t("همه انواع")],
      ['pasarguard', 'PasarGuard'],
      ['rebecca', 'Rebecca'],
    ].map(([val, label]) => `<option value="${val}"${f.kind === val ? ' selected' : ''}>${label}</option>`).join('');
    const statusOpts = [
      ['', t("همه وضعیت‌ها")],
      ['running', t("در حال اجرا")],
      ['stopped', t("متوقف")],
      ['limited', t("متوقف با محدودیت")],
      ['missing', t("پیدا نشد")],
      ['over', t("رسیده به سقف یا انقضا")],
    ].map(([val, label]) => `<option value="${val}"${f.status === val ? ' selected' : ''}>${label}</option>`).join('');
    return t("<div class=\"card\" style=\"padding:14px 16px\">\n        <div class=\"flex\" style=\"flex-wrap:wrap;gap:10px;align-items:center\">\n          <div class=\"search-box\" style=\"margin:0;min-width:210px\">\n            <input id=\"filter-q\" type=\"search\" data-filter=\"q\" placeholder=\"جستجو در نام، کلید یا سرور…\" value=\"{0}\" autocomplete=\"off\" aria-label=\"جستجو در نودها\">\n          </div>\n          <select id=\"filter-server\" data-filter=\"server\" aria-label=\"فیلتر سرور\" style=\"width:auto;max-width:220px\">\n            <option value=\"\">همه سرورها</option>{1}\n          </select>\n          <select id=\"filter-kind\" data-filter=\"kind\" aria-label=\"فیلتر نوع نود\" style=\"width:auto;max-width:170px\">{2}</select>\n          <select id=\"filter-status\" data-filter=\"status\" aria-label=\"فیلتر وضعیت نود\" style=\"width:auto;max-width:220px\">{3}</select>\n          <button type=\"button\" id=\"nodes-clear-btn\" class=\"btn btn-sm btn-ghost\" data-action=\"nodes-clear-filters\" style=\"{4}\">{5} پاک‌کردن فیلترها</button>\n          <span id=\"nodes-result-count\" class=\"muted text-sm\" style=\"margin-inline-start:auto\">{6}</span>\n        </div>\n      </div>\n      <div class=\"mt-2\" id=\"nodes-table-wrap\">{7}</div>", esc(f.q), serverOpts, kindOpts, statusOpts, active ? '' : 'display:none', ico('x', 13), esc(nodesCountText(nodes.length, all.length)), renderNodesBody(nodes, all));
  }

  // ------------------------------------------------------------------ //
  // Node detail
  // ------------------------------------------------------------------ //

  function renderNodeDetail() {
    const back = t("<a class=\"back-link\" href=\"#/nodes\">→ بازگشت به نودها</a>");
    if (state.detailError && !state.nodeDetail) {
      return t("{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🔍</div><h3>نود پیدا نشد</h3><p>{1}</p>\n          <a class=\"btn btn-primary\" href=\"#/nodes\">بازگشت به فهرست نودها</a>\n        </div></div>", back, esc(state.detailError));
    }
    const d = state.nodeDetail;
    if (!d || !d.node) return `${back}${loadingCard(t("در حال دریافت اطلاعات نود…"))}`;
    const n = d.node;
    const srv = d.server || {};
    const id = Number(n.id);
    const si = nodeStateInfo(n);
    const li = limitStateInfo(n);
    const running = Boolean(n.present) && n.state === 'running';
    const overLimit = Boolean(n.enforce) && (n.limit_state === 'exceeded' || n.limit_state === 'expired');
    const serverOnline = srv.status === 'online';

    const head = t("<div class=\"detail-head\">\n        <div style=\"min-width:0\">\n          <div class=\"title-row\">\n            <h1>{0}</h1>\n            {1}\n            {2}\n            <span class=\"pill pill-muted\">{3}</span>\n          </div>\n          <div class=\"sub\">سرور میزبان: <a href=\"#/servers/{4}\" style=\"color:var(--blue)\">{5}</a> · کلید نود: <span class=\"mono\">{6}</span></div>\n        </div>\n        <div class=\"detail-actions\">\n          {7}\n          {8}\n          {9}\n          <button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-limits\" data-node-id=\"{10}\">{11} محدودیت‌ها</button>\n          {12}\n        </div>\n      </div>", esc(n.display_name || n.name || n.node_key), kindBadge(n.kind), pill(si.text, si.tone), esc(li.text), Number(n.server_id), esc(srv.name || n.server_name || `#${n.server_id}`), esc(n.node_key), n.present && running ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"node-action\" data-kind=\"restart\" data-node-id=\"{0}\">{1} ری‌استارت</button>\n            <button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-action\" data-kind=\"stop\" data-node-id=\"{2}\">{3} توقف</button>", id, ico('restart', 13), id, ico('stop', 13)) : '', n.present && !running && !overLimit ? t("<button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"node-action\" data-kind=\"start\" data-node-id=\"{0}\">{1} روشن‌کردن</button>", id, ico('play', 13)) : '', n.present ? t("<button type=\"button\" class=\"btn btn-sm\" data-action=\"open-node-logs\" data-node-id=\"{0}\">{1} لاگ‌ها</button>", id, ico('logs', 13)) : '', id, ico('shield', 13), t("<button type=\"button\" class=\"btn btn-sm btn-danger\" data-action=\"node-delete\" data-node-id=\"{0}\">{1} حذف نود</button>", id, ico('trash', 13)));

    const banners = [];
    if (!serverOnline) {
      const ss = serverStatusInfo(srv.status || 'offline');
      banners.push(t("<div class=\"banner {0}\"><span class=\"b-ico\">!</span><div>سرور میزبان این نود در حال حاضر آنلاین نیست ({1}). وضعیت نمایش‌داده‌شده مربوط به آخرین ارتباط است و کنترل نود، دریافت لاگ و اعمال تغییرات محدودیت تا اتصال مجدد ایجنت در دسترس نیست.</div></div>", srv.status === 'pending' ? 'warn' : 'bad', esc(ss.text)));
    }
    if (!n.present) {
      banners.push(t("<div class=\"banner bad\"><span class=\"b-ico\">!</span><div>این نود در آخرین اسکن روی سرور پیدا نشد؛ ممکن است سرویس یا کانتینر آن حذف یا تغییر نام داده باشد. تا شناسایی مجدد، کنترل سرویس و دریافت لاگ در دسترس نیست.{0}</div></div>", serverOnline ? t(" از صفحه سرور «اسکن مجدد نودها» را اجرا کنید.") : ''));
    }
    if (li.banner) banners.push(li.banner);

    const used = n.traffic_ok ? Number(n.traffic_used || 0) : null;
    const limit = Number(n.limit_bytes || 0);
    const rawPct = limit > 0 && used !== null ? (100 * used) / limit : null;
    const widthPct = rawPct === null ? null : Math.max(0, Math.min(100, rawPct));
    const remaining = n.remaining_bytes === null || n.remaining_bytes === undefined
      ? (limit > 0 && used !== null ? Math.max(0, limit - used) : null)
      : Number(n.remaining_bytes);
    const sourceText = n.traffic_source === 'xray'
      ? t("Xray API (آمار user>>>)")
      : (n.traffic_source === 'nic' ? t("کارت شبکه سرور (تقریبی)") : '—');

    let trafficBlock;
    if (used === null) {
      trafficBlock = t("<div class=\"banner warn\" style=\"margin-bottom:0\"><span class=\"b-ico\">!</span><div>داده ترافیک از ایجنت دریافت نشده است. اگر نود هنوز اجرا نشده یا API آمار Xray در دسترس نباشد، سنجش ترافیک ممکن نیست.</div></div>");
    } else if (limit > 0) {
      const tone = rawPct >= 90 ? 'bad' : (rawPct >= 70 ? 'warn' : 'ok');
      trafficBlock = t("<div class=\"flex-between\" style=\"align-items:flex-end;gap:12px;flex-wrap:wrap\">\n          <div>\n            <div class=\"muted text-sm\">ترافیک مصرفی از سقف تعیین‌شده</div>\n            <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0} <small class=\"muted\" style=\"font-size:13px;font-weight:500\">/ {1}</small></div>\n          </div>\n          <div class=\"text-sm\" style=\"text-align:end\">\n            <div>{2} از سقف</div>\n            <div class=\"muted\">{3}</div>\n          </div>\n        </div>\n        <div class=\"mt-1\">{4}</div>", esc(fmtBytes(used)), esc(fmtBytes(limit)), esc(fmtPct(rawPct)), remaining > 0 ? t("باقیمانده: {0}", esc(fmtBytes(remaining))) : t("سقف تکمیل شده است"), bar(widthPct, tone, false));
    } else {
      trafficBlock = t("<div>\n          <div class=\"muted text-sm\">ترافیک مصرفی (بدون سقف تعیین‌شده)</div>\n          <div style=\"font-size:24px;font-weight:800;letter-spacing:.2px\">{0}</div>\n        </div>", esc(fmtBytes(used)));
    }

    const trafficCard = t("<div class=\"card\">\n        <div class=\"card-title\">\n          <h2>{0} ترافیک و محدودیت‌ها</h2>\n          <span class=\"hint\">{1}</span>\n        </div>\n        {2}\n        <div class=\"divider\"></div>\n        <div class=\"kv\">\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n        </div>\n        <div class=\"flex mt-2\" style=\"flex-wrap:wrap\">\n          <button type=\"button\" class=\"btn btn-sm btn-primary\" data-action=\"open-node-limits\" data-node-id=\"{13}\">{14} ویرایش محدودیت‌ها</button>\n          <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"reset-traffic\" data-node-id=\"{15}\">{16} ریست شمارنده ترافیک</button>\n        </div>\n      </div>", ico('bolt', 16), n.traffic_last_at ? t("آخرین به‌روزرسانی ترافیک: {0}", esc(fmtAgo(n.traffic_last_at))) : t("هنوز داده ترافیکی دریافت نشده"), trafficBlock, kvItem(t("وضعیت محدودیت"), esc(li.text)), kvItem(t("سقف ترافیک"), limit > 0 ? tn(limit, "{0} <span class=\"muted mono\">({1} بایت)</span>", esc(fmtBytes(limit)), esc(fmtNum(limit))) : t("<span class=\"muted\">بدون سقف</span>")), kvItem(t("نرخ لحظه‌ای"), used === null ? '<span class="muted">—</span>' : esc(fmtRate(n.traffic_rate || 0))), kvItem(t("منبع سنجش ترافیک"), esc(sourceText)), kvItem(t("محدودیت زمانی (انقضا)"), n.expires_at ? `${esc(fmtDateTime(n.expires_at))} <span class="muted">(${esc(fmtRemaining(n.expires_in))})</span>` : t("<span class=\"muted\">بدون محدودیت زمانی</span>")), kvItem(t("اعمال خودکار محدودیت"), n.enforce ? t("روشن") : t("<span class=\"muted\">خاموش</span>")), kvItem(t("وضعیت محاسبه محدودیت"), `<span class="mono">${esc(limitStateLabel(n.limit_state))}</span>`), kvItem(t("شمارنده کل ایجنت"), used === null ? '<span class="muted">—</span>' : tn(n.traffic_total, "{0} <span class=\"muted mono\">({1} بایت)</span>", esc(fmtBytes(n.traffic_total)), esc(fmtNum(n.traffic_total)))), kvItem(t("مبنای محاسبه مصرف"), used === null ? '<span class="muted">—</span>' : tn(n.traffic_base, "{0} <span class=\"muted mono\">({1} بایت)</span>", esc(fmtBytes(n.traffic_base)), esc(fmtNum(n.traffic_base)))), kvItem(t("آخرین داده ترافیک"), n.traffic_last_at ? `${esc(fmtDateTime(n.traffic_last_at))} <span class="muted">(${esc(fmtAgo(n.traffic_last_at))})</span>` : '<span class="muted">—</span>'), id, ico('shield', 13), id, ico('refresh', 13));

    const cpuPct = n.cpu_pct === null || n.cpu_pct === undefined ? null : Number(n.cpu_pct);
    const cores = n.cores === null || n.cores === undefined ? null : Number(n.cores);
    const cpuBarPct = cpuPct === null ? null : Math.max(0, Math.min(100, cpuPct));
    const memPct = n.mem_limit_bytes ? pctOf(n.mem_bytes, n.mem_limit_bytes) : null;
    const resourceCards = [
      resCard({
        label: t("پردازنده (CPU)"),
        value: cpuPct === null ? '—' : t("{0} <small>از یک هسته</small>", esc(fmtPct(cpuPct))),
        pct: cpuBarPct,
        tone: barTone(cpuBarPct),
        foot: cores
          ? tn(cores, "<span>{0} هسته سرور</span>{1}", esc(fmtNum(cores)), cpuPct !== null ? t("<span>معادل {0} از کل سرور</span>", esc(fmtPct(cpuPct / cores))) : '')
          : '',
      }),
      resCard({
        label: t("حافظه مصرفی"),
        value: n.mem_bytes === null || n.mem_bytes === undefined
          ? '—'
          : `${esc(fmtBytes(n.mem_bytes))}${n.mem_limit_bytes ? ` <small>/ ${esc(fmtBytes(n.mem_limit_bytes))}</small>` : ''}`,
        pct: memPct,
        tone: barTone(memPct),
        foot: n.mem_limit_bytes ? t("<span>{0} از سقف حافظه</span>", esc(fmtPct(memPct))) : t("<span>بدون سقف حافظه تعیین‌شده</span>"),
      }),
      resCard({
        label: t("پروسه‌ها (PIDs)"),
        value: n.pids === null || n.pids === undefined ? '—' : tn(n.pids, "{0} <small>پروسه</small>", esc(fmtNum(n.pids))),
        pct: null,
        foot: '',
      }),
      resCard({
        label: t("دیسک نود"),
        value: n.disk_bytes === null || n.disk_bytes === undefined ? '—' : t("{0} <small>حجم داده روی دیسک</small>", esc(fmtBytes(n.disk_bytes))),
        pct: null,
        foot: n.data_dir ? `<span class="mono">${esc(n.data_dir)}</span>` : '',
      }),
    ].join('');
    const resourcesCard = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} منابع نود</h2><span class=\"hint\">مصرف لحظه‌ای سرویس یا کانتینر نود</span></div>\n        <div class=\"res-grid\">{1}</div>\n      </div>", ico('server', 16), resourceCards);

    const historyCard = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} تاریخچه نود</h2>{1}</div>\n        {2}\n      </div>", ico('activity', 16), rangePills('node', state.historyRange.node), renderNodeCharts());

    const muted = '<span class="muted">—</span>';
    const monoOr = (v) => (v ? `<span class="mono">${esc(v)}</span>` : muted);
    const modeText = n.mode === 'docker' ? t("کانتینر داکر") : (n.mode === 'binary' ? t("باینری systemd") : (n.mode || '—'));
    const specsCard = t("<div class=\"card\">\n        <div class=\"card-title\"><h2>{0} مشخصات نود</h2></div>\n        <div class=\"kv\">\n          {1}\n          {2}\n          {3}\n          {4}\n          {5}\n          {6}\n          {7}\n          {8}\n          {9}\n          {10}\n          {11}\n          {12}\n          {13}\n          {14}\n          {15}\n          {16}\n          {17}\n          {18}\n        </div>\n      </div>", ico('nodes', 16), kvItem(t("نوع نود"), kindBadge(n.kind)), kvItem(t("کلید نود (node_key)"), monoOr(n.node_key)), kvItem(t("نام اصلی"), n.name ? esc(n.name) : muted), kvItem(t("نام نمایشی (alias)"), n.alias ? esc(n.alias) : muted), kvItem(t("حالت استقرار"), esc(modeText)), kvItem(t("نام سرویس systemd"), monoOr(n.service_name)), kvItem(t("نام کانتینر"), monoOr(n.container_name)), kvItem(t("پوشه برنامه"), monoOr(n.app_dir)), kvItem(t("پوشه داده"), monoOr(n.data_dir)), kvItem(t("پورت سرویس"), n.service_port ? esc(fmtNum(n.service_port)) : muted), kvItem(t("پورت API"), n.api_port ? esc(fmtNum(n.api_port)) : muted), kvItem(t("نسخه"), n.version ? `<span class="mono">${esc(n.version)}</span>` : muted), kvItem(t("نسخه Xray"), n.xray_version ? `<span class="mono">${esc(n.xray_version)}</span>` : muted), kvItem(t("سرور میزبان"), `<a href="#/servers/${Number(n.server_id)}" style="color:var(--blue)">${esc(srv.name || n.server_name || `#${n.server_id}`)}</a>`), kvItem(t("شناسه نود"), `#${esc(id)}`), kvItem(t("اولین مشاهده"), n.first_seen ? esc(fmtDateTime(n.first_seen)) : muted), kvItem(t("آخرین مشاهده"), n.last_seen ? `${esc(fmtDateTime(n.last_seen))} <span class="muted">(${esc(fmtAgo(n.last_seen))})</span>` : muted), kvItem(t("آخرین وضعیت شناسایی"), n.present ? t("پیدا شد") : t("<span style=\"color:#ffb4b4\">پیدا نشد</span>")));

    return `${back}${head}${banners.join('')}${trafficCard}${resourcesCard}${historyCard}${specsCard}`;
  }

  // ------------------------------------------------------------------ //
  // Activity log
  // ------------------------------------------------------------------ //

  function renderActivityView() {
    if (state.audit === null) {
      if (state.loadError) return errorCard(state.loadError, true);
      return loadingCard(t("در حال دریافت گزارش فعالیت…"));
    }
    const entries = state.audit || [];
    const head = t("<div class=\"section-head\">\n        <h2>{0} رویدادهای اخیر پنل <span class=\"sub\">{1}</h2>\n        <button type=\"button\" class=\"btn btn-sm btn-ghost\" data-action=\"refresh\">{2} بروزرسانی</button>\n      </div>", ico('activity', 16), entries.length ? tn(entries.length, "{0} رویداد</span>", fmtNum(entries.length)) : '', ico('refresh', 13));
    if (!entries.length) {
      return t("{0}<div class=\"card\"><div class=\"empty\">\n          <div class=\"e-ico\">🗒️</div><h3>هنوز رویدادی ثبت نشده است</h3>\n          <p>ورودها، تغییرات محدودیت نودها، دستورات و ویرایش سرورها در این بخش ثبت می‌شوند.</p>\n        </div></div>", head);
    }
    const items = entries.map((e) => {
      const label = t(ACTION_LABELS[e.action] || e.action || t("رویداد"));
      const bad = /fail|error|denied/i.test(String(e.action || ''));
      return `<div class="tl-item">
          <div class="tl-time" title="${esc(fmtDateTime(e.ts))}">${esc(fmtDateTime(e.ts))}</div>
          <div class="tl-main">
            <div class="tl-title"><span${bad ? ' style="color:#ffb4b4"' : ''}>${esc(label)}</span>${e.username ? `<span class="tl-user">${esc(e.username)}</span>` : ''}</div>
            ${e.detail ? `<div class="tl-detail">${esc(e.detail)}</div>` : ''}
          </div>
        </div>`;
    }).join('');
    return `${head}<div class="card"><div class="timeline">${items}</div></div>`;
  }

  // ------------------------------------------------------------------ //
  // Settings
  // ------------------------------------------------------------------ //

  function renderSettingsView() {
    const s = state.settings;
    if (!s) {
      if (state.loadError) return errorCard(state.loadError, true);
      return loadingCard(t("در حال دریافت تنظیمات پنل…"));
    }
    const origin = `${location.protocol}//${location.host}`;
    const publicUrl = s.public_url || '';
    const me = state.me || {};
    const tips = [
      t("<li>ارتباط ایجنت‌ها با پنل و ورود شما به پنل از طریق HTTP انجام می‌شود؛ توکن نصب و داده‌ها روی بستر شبکه منتقل می‌شوند. توصیه می‌شود پنل را پشت یک پروکسی معکوس با HTTPS (مثل Caddy یا Nginx) قرار دهید، آدرس عمومی را با <span class=\"mono\">https://</span> وارد کنید و پورت خود پنل را مستقیماً روی اینترنت باز نگذارید.</li>"),
      t("<li>اگر پنل گواهی TLS معتبر دارد، در زمان ساخت دستور نصب گزینه «گواهی TLS پنل معتبر نیست» را فعال نکنید تا از <span class=\"mono\">-k</span> و <span class=\"mono\">--insecure</span> استفاده نشود.</li>"),
      t("<li>توکن نصب یک‌بارمصرف است و با اولین اتصال موفق ایجنت باطل می‌شود. با «توکن نصب جدید» در صفحه سرور، توکن قبلی باطل و اتصال ایجنت فعلی قطع می‌شود و باید دستور نصب جدید را روی سرور اجرا کنید.</li>"),
      t("<li>تمام داده‌های پنل (سرورها، نودها، تنظیمات محدودیت، تاریخچه و گزارش فعالیت) در یک فایل SQLite در مسیر <span class=\"mono\">/var/lib/nodeguard/nodeguard.db</span> نگهداری می‌شود. برای پشتیبان‌گیری امن (حتی هنگام اجرای سرویس) این دستور را روی سرور پنل اجرا کنید:\n        <div class=\"code-wrap mt-1\"><pre class=\"code-block\">sqlite3 /var/lib/nodeguard/nodeguard.db \".backup '/root/nodeguard-backup.db'\"</pre></div></li>"),
      t("<li>پس از به‌روزرسانی کد پنل در <span class=\"mono\">/opt/nodeguard</span>، سرویس را با <span class=\"mono\">systemctl restart nodeguard-panel</span> دوباره راه‌اندازی کنید. برای به‌روزرسانی ایجنت‌ها از دکمه «به‌روزرسانی ایجنت» در صفحه هر سرور استفاده کنید.</li>"),
    ].join('');

    return t("<div class=\"detail-head\">\n        <div>\n          <div class=\"title-row\"><h1>تنظیمات پنل</h1></div>\n          <div class=\"sub\">نسخه پنل: <span class=\"mono\">{0}</span>{1}</div>\n        </div>\n      </div>\n      <div class=\"grid grid-2\" style=\"align-items:start\">\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{2} تنظیمات عمومی</h2></div>\n          <form data-form=\"settings\" novalidate>\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"set-public-url\">آدرس عمومی پنل (اختیاری)</label>\n              <input id=\"set-public-url\" name=\"public_url\" type=\"url\" dir=\"ltr\" value=\"{3}\" placeholder=\"{4}\" autocomplete=\"off\">\n              <span class=\"help\">در ساخت دستور نصب ایجنت استفاده می‌شود. اگر خالی باشد، آدرس فعلی مرورگر (<span class=\"mono\">{5}</span>) مبنا قرار می‌گیرد. اگر پنل پشت دامنه یا پروکسی HTTPS است، آدرس کامل مثل <span class=\"mono\">https://panel.example.com</span> را وارد کنید.</span>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"set-retention\">مدت نگهداری تاریخچه (روز)</label>\n                <input id=\"set-retention\" name=\"retention_days\" type=\"number\" min=\"1\" max=\"90\" step=\"1\" value=\"{6}\" dir=\"ltr\">\n                <span class=\"help\">نمونه‌های منابع سرور و ترافیک نودها چند روز نگه داشته شوند (۱ تا ۹۰).</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-push\">بازه ارسال ایجنت (ثانیه)</label>\n                <input id=\"set-push\" name=\"push_interval\" type=\"number\" min=\"2\" max=\"60\" step=\"1\" value=\"{7}\" dir=\"ltr\">\n                <span class=\"help\">فاصله پیش‌فرض heartbeat ایجنت‌ها (۲ تا ۶۰ ثانیه). از اتصال بعدی ایجنت‌ها اعمال می‌شود.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"set-sample\">بازه نمونه‌برداری ترافیک (ثانیه)</label>\n                <input id=\"set-sample\" name=\"sample_interval\" type=\"number\" min=\"1\" max=\"10\" step=\"0.5\" value=\"{8}\" dir=\"ltr\">\n                <span class=\"help\">هر چند ثانیه یک‌بار شمارنده ترافیک Xray نودها خوانده شود (۱ تا ۱۰ ثانیه). مقدار بیشتر فشار روی نودها را کم می‌کند و چون شمارنده‌ها تجمعی‌اند، مجموع ترافیک دقیق می‌ماند.</span>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">ذخیره تنظیمات</button>\n            </div>\n          </form>\n        </div>\n        <div class=\"card\">\n          <div class=\"card-title\"><h2>{9} تغییر رمز عبور</h2></div>\n          <form data-form=\"change-password\" novalidate autocomplete=\"off\">\n            <div class=\"form-error\" role=\"alert\"></div>\n            <div class=\"field\">\n              <label for=\"pw-current\">رمز عبور فعلی</label>\n              <input id=\"pw-current\" name=\"current_password\" type=\"password\" autocomplete=\"current-password\" dir=\"ltr\" required>\n            </div>\n            <div class=\"form-grid\">\n              <div class=\"field\">\n                <label for=\"pw-new\">رمز عبور جدید</label>\n                <input id=\"pw-new\" name=\"new_password\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n                <span class=\"help\">حداقل ۸ کاراکتر.</span>\n              </div>\n              <div class=\"field\">\n                <label for=\"pw-new2\">تکرار رمز عبور جدید</label>\n                <input id=\"pw-new2\" name=\"new_password2\" type=\"password\" autocomplete=\"new-password\" dir=\"ltr\" minlength=\"8\" required>\n              </div>\n            </div>\n            <div class=\"form-actions\">\n              <button type=\"submit\" class=\"btn btn-primary\">تغییر رمز عبور</button>\n            </div>\n          </form>\n        </div>\n      </div>\n      <div class=\"card\" style=\"margin-top:14px\">\n        <div class=\"card-title\"><h2>{10} نکات امنیتی و پشتیبان‌گیری</h2></div>\n        <ul class=\"concept-list\" style=\"margin-top:0\">{11}</ul>\n      </div>", esc(s.panel_version || me.panel_version || '—'), me.username ? t(" · کاربر: {0}", esc(me.username)) : '', ico('settings', 16), esc(publicUrl), esc(origin), esc(origin), esc(s.retention_days), esc(s.push_interval), esc(s.sample_interval), ico('shield', 16), ico('key', 16), tips);
  }

  function renderNotFound() {
    return t("<div class=\"card\"><div class=\"empty\">\n        <div class=\"e-ico\">🧭</div>\n        <h3>صفحه پیدا نشد</h3>\n        <p>آدرس درخواستی در پنل وجود ندارد یا حذف شده است.</p>\n        <a class=\"btn btn-primary\" href=\"#/\">بازگشت به داشبورد</a>\n      </div></div>");
  }

  // ------------------------------------------------------------------ //
  // Boot
  // ------------------------------------------------------------------ //

  async function boot() {
    applyDocumentLang();
    setInterval(tick, 1000);
    try {
      const setup = await api('/setup/status');
      if (setup && setup.needs_setup) {
        renderSetup(setup);
        return;
      }
    } catch (err) {
      // Older panel or temporary network error: fall through to the normal boot path.
    }
    try {
      const me = await api('/me');
      if (me && me.username) {
        state.me = me;
        state.user = { username: me.username };
        if (!location.hash) {
          try { history.replaceState(null, '', '#/'); } catch (err) { /* ignore */ }
        }
        renderShell();
        await navigate();
        return;
      }
      renderLogin();
    } catch (err) {
      if (err && err.status === 401) renderLogin();
      else renderLogin((err && (err.rawDetail || err.message)) || MSG.connectFailed);
    }
  }

  boot();
})();
