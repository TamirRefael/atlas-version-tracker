<div dir="rtl">

# Atlas

Atlas היא מערכת פנימית ומקומית לניהול קבוצות מערכות, בדיקת גרסאות ושמירת היסטוריה. הממשק בעברית וב־RTL וכל נכסי ה־CSS וה־JavaScript מקומיים — אין שימוש ב־CDN, בענן, ב־Node.js או ב־React.

## דרישות

- Windows 10/11 או Windows Server.
- Python 3.10 ומעלה.
- גישה רק ליעדי SSH, URL או OpenShift הנדרשים.

## התקנה נקייה

מתיקיית הפרויקט:

</div>

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

<div dir="rtl">

ערכו את &lrm;`.env` לפני ההפעלה. לאחר מכן:

</div>

```powershell
.\start_atlas.bat
```

<div dir="rtl">

היישום זמין כברירת מחדל בכתובת `http://127.0.0.1:5000`.

## הגדרת &lrm;`.env`

Atlas טוען אוטומטית קובץ &lrm;`.env` מתיקיית הפרויקט. הקובץ מכיל זוגות פשוטים במבנה `KEY=VALUE`; אין להכניס אותו ל־ZIP או למערכת ניהול גרסאות.

הגדרות נדרשות לפריסה:

</div>

```dotenv
ATLAS_SECRET_KEY=מפתח-ארוך-ואקראי-לחתימת-session
ATLAS_ADMIN_PASSWORD=סיסמת-מנהל-חזקה
```

<div dir="rtl">

אין סיסמת מנהל ברירת מחדל. אם `ATLAS_ADMIN_PASSWORD` חסר, כניסת המנהל חסומה ומוצגת הודעה בעברית. ניתן לייצר מפתח Session באמצעות:

</div>

```powershell
py -3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

<div dir="rtl">

הגדרות נוספות:

| משתנה | ברירת מחדל | משמעות |
|---|---:|---|
| `ATLAS_ENCRYPTION_KEY` | ריק | מפתח להצפנת סיסמאות ו־Tokens במסד (מומלץ מאוד) |
| `ATLAS_ADMIN_SESSION_MINUTES` | `30` | תוקף Session מנהל |
| `ATLAS_REQUEST_TIMEOUT` | `15` | timeout לבדיקות רשת |
| `ATLAS_PROVIDER_CHECK_TIMEOUT` | `120` (שניות) | תקרת זמן כוללת לבדיקת ספק בודדת (SSH/URL/OpenShift/תיקייה מקומית) — רשת ביטחון נוספת מעבר ל-`ATLAS_REQUEST_TIMEOUT` הפנימי, למקרה של ספק תקוע לחלוטין (למשל mount רשת תקוע בתיקייה מקומית, שאין לה timeout פנימי משלה). ערך לא חוקי (לא מספר שלם) עוצר את עליית השרת עם הודעה ברורה, כמו כל משתנה מבוסס `env_int` אחר. בחריגה, הבדיקה מסתיימת מיד בסטטוס `failed` עם הודעה שהבדיקה חרגה מזמן ההמתנה — כמו כל כשל בדיקה אחר, לא קריסה; פרטים נוספים (כולל ה-thread התקוע שממשיך ברקע) בסעיף 2.1 של `docs/OPERATIONS.md` |
| `ATLAS_CHECK_CACHE_SECONDS` | `20` | חלון זמן לשימוש בתוצאת בדיקה אחרונה |
| `ATLAS_SSH_STRICT_HOST_KEYS` | `false` | ‏`false` מקבל שרתי SSH לא מוכרים אוטומטית (כמו הסקריפטים המקוריים); `true` דורש known hosts |
| `ATLAS_HOST` | `127.0.0.1` | כתובת ההאזנה; `0.0.0.0` לחשיפה לרשת |
| `ATLAS_PORT` | `5000` | פורט היישום |
| `ATLAS_DEBUG` | `false` | **פיתוח מקומי בלבד — לעולם לא בייצור**, ראו אזהרה למטה |
| `ATLAS_HTTPS` | `false` | Secure cookie; **יש להפעיל במפורש** כאשר האתר מוגש ב־HTTPS, כולל מאחורי פרוקסי הפוך — ראו הערה למטה על זיהוי `X-Forwarded-Proto` |
| `ATLAS_AUTO_CHECK_DAYS` | `0` | זריעה **חד-פעמית בלבד** לתדירות הבדיקה האוטומטית, **בימים**, בעליית שרת ראשונה על מסד ריק. לאחר מכן התדירות נשלטת דרך טבלת `automation_settings` וממשק "הגדרות אוטומציה" ב-&lrm;`/admin` (מנהל בלבד), ללא צורך בהפעלה מחדש — ראו `docs/OPERATIONS.md` סעיף 3 |
| `ATLAS_AUTO_CHECK_MINUTES` | `0` | **מיושן, נתמך לתאימות לאחור.** אם `ATLAS_AUTO_CHECK_DAYS` אינו מוגדר (או 0), ערך זה מומר לימים שלמים בעיגול כלפי מעלה עבור אותה זריעה חד-פעמית. לא ניתן עוד להגדיר תדירות קטנה מיום |
| `ATLAS_MAX_CONCURRENT_CHECKS` | `4` | מספר בדיקות סינכרוניות מקביליות; מעבר לכך מוחזר 429 |
| `ATLAS_MAX_REQUEST_KB` | `10240` | תקרת גודל בקשה ב-KB (מעבר לכך מוחזר 413) |
| `ATLAS_HISTORY_PAGE_LIMIT` | `1000` | ברירת מחדל לרשימת הרצות בלבד (`GET /api/runs`, &lrm;`?limit=` לשינוי). `GET /api/history` משתמש ב-&lrm;`?page=`/&lrm;`?page_size=` משלו (ברירת מחדל 20, תקרה 10,000) ואינו קורא משתנה זה. |
| `ATLAS_NOTIFICATION_PAGE_LIMIT` | `100` | כמה התראות נשלחות בכל טעינה של הפעמון (שנטען כל 45 שניות). תקרה קשיחה: 500. התשובה מכילה גם `total`, כך שהממשק מציג "מוצגות N מתוך M" ולא חותך בשקט. |
| `ATLAS_NOTIFICATION_RETENTION_DAYS` | `90` | אחרי כמה ימים התראה **שטופלה** (`resolved`/`cancelled`) נמחקת אוטומטית. `0` = לא למחוק. התראות פתוחות (`open`/`in_progress`) **אינן נמחקות בשום גיל** — התראה שאף אחד לא טיפל בה לא תיעלם. הסריקה רצה על ה-scheduler הקיים ואינה תלויה בתדירות הבדיקה האוטומטית. |
| `ATLAS_EXPORTS_DIR` | `Backend/exports` | **מוגדר אך אינו בשימוש כרגע בפועל.** מיועד כתיקיית יעד לקבצי Excel/PDF/CSV — אך נכון לגרסה זו, `ExportService`/`routes/exports.py` מייצרים כל קובץ ייצוא **בזיכרון בלבד** ומחזירים אותו ישירות בתגובת ה-HTTP (`send_file` מתוך `BytesIO`), בלי לכתוב אותו לדיסק בכלל — כך שערך המשתנה הזה כרגע אינו משפיע על שום דבר. פורט לתשומת לב עתידית ב-`docs/KNOWN_ISSUES.md` |
| `ATLAS_DB_BACKUP_KEEP` | `14` | מספר גיבויי מסד שנשמרים (0 = כבוי) |
| `ATLAS_DB_BACKUP_INTERVAL_HOURS` | `24` | גיבוי תקופתי בזמן ריצה, בשעות (0 = רק בהפעלה) |
| `ATLAS_BACKUP_DIR` | ריק | תיקיית יעד לגיבויים; ריק = `instance/backups`, מומלץ כונן אחר |
| `ATLAS_THREADS` | `8` | ‏threads של שרת הייצור (waitress) |
| `ATLAS_LOG_LEVEL` | `INFO` | רמת רישום ללוג: `DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`; ערך לא חוקי מדולג בחזרה ל-`INFO` עם אזהרה |

**משתני סביבה בוליאניים** (`ATLAS_DEBUG`, `ATLAS_HTTPS`, `ATLAS_SSH_STRICT_HOST_KEYS`): מתקבל רק `true`/`false` — לא רגיש לרישיות ורווחים מיותרים בתחילת/סוף הערך מוסרים אוטומטית (&lrm;`" True "‎`, `TRUE`, `false` — כולם תקינים). ערך שאינו ריק/חסר ואינו `true`/`false` (למשל שגיאת הקלדה כמו `ture`) **אינו** הופך בשקט ל-`false` — השרת ממשיך לעלות עם ברירת המחדל הקיימת, אך עם אזהרה ברורה ב-`atlas.log` שמציינת את שם המשתנה והערך שהתקבל.

היישום רץ בייצור עם שרת ה־WSGI ‏waitress (מותקן מ־`requirements.txt`).
לוג ריצה נכתב ל־`instance/atlas.log` (קובץ מתגלגל), ובכל הפעלה נשמר גיבוי
של המסד ב־`instance/backups`. פירוט תפעולי מלא: `docs/OPERATIONS.md`.

> **`X-Forwarded-Proto` — מצב נוכחי (רדום כברירת מחדל):** Atlas מזהה
> ברמת ה-session אם הבקשה מגיעה עם `X-Forwarded-Proto: https` ומסמן את
> ה-cookie כ-Secure גם בלי `ATLAS_HTTPS=true` (הגנת-עומק לפריסות עם
> פרוקסי הפוך שמסיים TLS). **אך waitress עצמו, בהגדרת ברירת המחדל
> שהיישום מפעיל אותו איתה, מסיר כותרות `X-Forwarded-*` מכל בקשה שמגיעה
> ממקור שלא הוגדר כ-`trusted_proxy`** — ואף מקור אינו מוגדר ככזה כיום.
> כלומר הזיהוי הזה **אינו פעיל בפועל** בהתקנה הנוכחית, ואינו תחליף
> ל-`ATLAS_HTTPS=true`: **מאחורי פרוקסי הפוך יש להמשיך להגדיר
> `ATLAS_HTTPS=true` במפורש**, בדיוק כמו היום. הזיהוי ייכנס לתוקף בפועל
> רק אם `waitress.serve()` יוגדר בעתיד גם הוא לסמוך על אותו פרוקסי
> (שינוי תצורה נפרד, לא חלק מהגדרה זו).
>
> **אזהרה — `ATLAS_DEBUG=true`:** מיועד לפיתוח מקומי בלבד. הוא (1) מפעיל
> את שרת הפיתוח של Flask במקום waitress; (2) מפעיל את ה-debugger
> האינטראקטיבי של Werkzeug — דפדפן שמגיע לשגיאה יכול להריץ קוד Python
> שרירותי על השרת, סיכון אבטחה ממשי אם נחשף מעבר למחשב המקומי; (3) מכבה
> את מתזמן הבדיקה האוטומטית (`AutoCheckScheduler`) ואת מתזמן הגיבוי
> התקופתי (`BackupScheduler`), כדי שסשן דיבאג לא יריץ גם בדיקות רקע מול
> מערכות אמיתיות. אם `ATLAS_SECRET_KEY` אינו מוגדר, מצב זה הוא היחיד
> (מלבד בדיקות אוטומטיות) שבו השרת עדיין עולה — עם אזהרה בלוג, לא קריסה
> — בדיוק כדי לא להכביד על פיתוח מקומי מהיר. עליית שרת במצב זה כותבת
> **הודעת אזהרה אחת** ל-`atlas.log` שמציינת שהתזמון כבוי בגלל
> `ATLAS_DEBUG` ושמצב זה אינו מיועד לייצור — פעם אחת בעליית השרת, לא
> בכל בקשה/tick. ראו גם `GET /health/detailed` למטה, שמשקף מצב זה.

## בדיקת בריאות (health checks)

- **`GET /health`** — בדיקת חיות בסיסית וללא הרשאה, ללא שאילתת מסד
  נתונים: מאשרת רק שתהליך ה-WSGI פועל ומגיב. זהו ה-endpoint שמוגדר
  ב-`HEALTHCHECK` של ה-Dockerfile ומתאים למוניטור חיצוני (uptime
  monitor); ההתנהגות שלו לא השתנתה ולא תשתנה בלי תיאום תאימות-לאחור
  מפורש. דוגמת תגובה: &lrm;`{"status": "ok"}`.
- **`GET /health/detailed`** — משטח אבחון נוסף (לא מחליף את &lrm;`/health`),
  גם הוא ללא הרשאה (מידע תפעולי בלבד — לא נחשפים סודות/נתיבים/אישורים).
  מדווח על מצב ה-thread של כל אחד מהמתזמנים (בדיקה אוטומטית, גיבוי
  תקופתי) ומבחין בין "כבוי במכוון בגלל `ATLAS_DEBUG`" לבין "היה אמור
  לרוץ ולא רץ" (`dead`). דוגמאות תגובה:

</div>

  <pre dir="ltr"><code>{"status": "ok", "schedulers": {
  "auto_check": {"status": "alive"},
  "backup": {"status": "alive"}
}}</code></pre>

  <pre dir="ltr"><code>{"status": "ok", "schedulers": {
  "auto_check": {"status": "disabled", "reason": "ATLAS_DEBUG"},
  "backup": {"status": "disabled", "reason": "ATLAS_DEBUG"}
}}</code></pre>

  <pre dir="ltr"><code>{"status": "degraded", "schedulers": {
  "auto_check": {"status": "dead"},
  "backup": {"status": "disabled", "reason": "backup_disabled_by_configuration"}
}}</code></pre>

<div dir="rtl">

  `status: "degraded"` (top-level) מופיע רק כאשר מתזמן שהיה אמור לרוץ
  נמצא `dead`. גיבוי תקופתי מדווח `disabled`/`backup_disabled_by_configuration`
  כאשר `ATLAS_DB_BACKUP_INTERVAL_HOURS` או `ATLAS_DB_BACKUP_KEEP` הם `0`
  — מצב תקין ומכוון, לא כשל. פירוט מלא: `docs/OPERATIONS.md` סעיף 7.1.

## הצפנת סודות

כאשר `ATLAS_ENCRYPTION_KEY` מוגדר, ערכי `password` ו־`token` חדשים מוצפנים ב־Fernet לפני שמירתם. הערכים המפוענחים זמינים רק לשכבת שירותי החיבור ואינם מוחזרים ל־Frontend או ל־API.

יצירת מפתח:

</div>

```powershell
py -3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

<div dir="rtl">

העתיקו את התוצאה ל־&lrm;`.env`:

</div>

```dotenv
ATLAS_ENCRYPTION_KEY=המפתח-שנוצר
```

<div dir="rtl">

יש לגבות את המפתח במקום מאובטח ונפרד. אובדן המפתח ימנע פענוח סודות קיימים, והחלפתו ללא הזנה מחדש של הסודות תגרום לכשל בבדיקות החיבור. מערכות ישנות ששמרו ערכים גלויים יוצפנו כאשר הסוד מוזן ונשמר מחדש.

## משתמשים, תפקידים והרשאות

Atlas משתמש במודל משתמשים עם תפקידים (`viewer` / `operator` / `admin`),
לא בסיסמת מנהל בודדת. `ATLAS_ADMIN_PASSWORD` משמש רק לזריעת חשבון
`admin` ראשוני בעליית שרת ראשונה על מסד ריק — לאחר מכן הכניסה היא דרך
אייקון המשתמש באתר (`POST /api/auth/login`), וניהול משתמשים נוספים
(הוספה, שינוי תפקיד, השבתה, איפוס סיסמה) נעשה דרך "ניהול משתמשים" בעמוד
הניהול, מנהל בלבד. לא ניתן להשבית או להוריד בדרגה את המנהל הפעיל
האחרון הנותר — הפעולה נחסמת במפורש כדי למנוע נעילה מוחלטת מהמערכת.

- יצירה, עריכה, מחיקה, מחיקה מרובה ושכפול של מערכות/תהליכים דורשים
  תפקיד `admin` — נאכף גם ברמת ה-API וגם ברמת ה-route של העמוד עצמו
  (לא רק הסתרת קישור/תוכן בצד הלקוח).
- עמודי "ניהול מערכות" (&lrm;`/admin`) ו"ניהול תהליכים" (&lrm;`/processes`) שניהם
  חסומים במלואם (401 למי שלא מחובר, 403 למחובר שאינו מנהל) — גם קישורי
  הניווט אליהם מוצגים רק למנהל.
- צפייה בגרסאות/היסטוריה/השוואות וייצוא נתונים (&lrm;`/versions`, &lrm;`/history`,
  &lrm;`/version-comparison`, &lrm;`/api/export/*`) אינם דורשים התחברות. הרצת בדיקת
  גרסה, הרצת השוואת גרסאות (כולל ייבוא Excel) דורשות תפקיד `operator` או
  `admin` — אורח לא מחובר ומשתמש בתפקיד `viewer` נחסמים גם ברמת ה-API
  (401/403 בהתאמה), לא רק בהסתרת כפתור בממשק.
- לאחר חמישה ניסיונות כניסה כושלים, המקור נחסם לחמש דקות.
- סיסמאות ו־Tokens לעולם אינם מוחזרים בתגובות API; סיסמת משתמש נשמרת
  כ-hash בלבד (`werkzeug.security`), לא בטקסט גלוי.
- שדה סוד ריק בעריכת מערכת משאיר את הערך הקודם ללא שינוי.
- אימות SSL פעיל כברירת מחדל. יש להשביתו בהגדרת מערכת רק במעבדה פנימית שבה אין תעודה תקינה.
- חיבור SSH מקבל כברירת מחדל שרתים לא מוכרים אוטומטית (בהתאם להתנהגות סקריפטי הבדיקה המקוריים). להקשחה יש להגדיר `ATLAS_SSH_STRICT_HOST_KEYS=true` ולטעון את מפתחות השרתים ל־known hosts.

מסד SQLite והסודות שבו מוגנים גם באמצעות הרשאות NTFS על תיקיית Atlas. מומלץ להגביל את הגישה לחשבון השירות בלבד.

## אוטומציה, אימות SA והתראות

- **בדיקה אוטומטית מתוזמנת** — תדירות הבדיקה למערכות מחוברות (לא כולל
  חיבור ידני) נשלטת דרך טבלת `automation_settings` וממשק "הגדרות
  אוטומציה" ב-&lrm;`/admin`, ללא הפעלה מחדש. פירוט מלא: `docs/OPERATIONS.md` סעיף 3.
- **אימות SA תקופתי** — למערכת בחיבור ידני (`MANUAL_VERSION`) ניתן
  להגדיר תזכורת אימות תקופתית (מרווח בימים) וללחוץ "הגרסה אומתה ללא
  שינוי" כדי לתעד אימות בהיסטוריה בלי לשנות את הגרסה. פירוט: `docs/OPERATIONS.md` סעיף 4.
- **התראות** — פעמון בראש העמוד (מנהלים בלבד) מתריע על כשל בדיקה
  אוטומטית, על מערכת SA שאיחרה באימות, ועל **כל שינוי גרסה** שזוהה
  (שם המערכת וה-Pod, מגרסה X לגרסה Y, מתי, ומי ביצע — או "אוטומציה"
  כשהשינוי נובע מהבדיקה המתוזמנת), עם מניעת כפילות, קריאה אישית
  לכל משתמש וטיפול משותף לכל המנהלים. פירוט: `docs/OPERATIONS.md` סעיף 5.
- **שדות תיאור מרובי-שורות** — תיאור מערכת ותיאור תהליך הם שדות טקסט
  חופשיים התומכים בכמה שורות, נשמרים ומיוצאים (Excel/PDF) במדויק כפי
  שהוזנו.

## התקדמות ומטמון בדיקות

בדיקת גרסאות מתבצעת ברצף, מערכת אחר מערכת, תחת רשומת
`version_check_runs` אחת. מסך הגרסאות מציג את שם המערכת הנוכחית, מונה
`X / Y` ואחוז התקדמות. כשל במערכת אחת אינו עוצר את יתר המערכות.

אם אחת המערכות נבדקה בתוך חלון המטמון, מוצגת בחירה בין שימוש בתוצאות
האחרונות לבין בדיקה חדשה. שימוש במטמון אינו מפעיל חיבור ואינו מוסיף רשומת
היסטוריה או `version_check_run`; הערכים נטענים ישירות מטבלת `systems`.
בדיקה חדשה עוקפת את המטמון, מפעילה את ספקי החיבור ושומרת run והיסטוריה
כרגיל. ברירת המחדל היא 20 שניות וניתן לשנותה באמצעות
`ATLAS_CHECK_CACHE_SECONDS`.

כאשר רק חלק מהמערכות נמצאות בחלון המטמון, ניתן לשלב את התוצאות השמורות
שלהן עם בדיקה חדשה של יתר המערכות. במקרה כזה ה־run וההיסטוריה כוללים רק
את המערכות שנבדקו בפועל. סגירת חלון הבחירה באמצעות X, ‏Esc או לחיצה על
הרקע מבטלת את הפעולה ואינה משנה תוצאות או נתונים.

## מסד SQLite וסכמת הנתונים

מסד ברירת המחדל הוא `instance/app.db` והוא נוצר אוטומטית בהפעלה הראשונה. אין להעביר אותו כחלק מקוד המקור.

הסכמה כוללת:

- `systems` — הגדרות מערכת, כולל שדות תזכורת אימות SA. שדות חיבור שאינם רלוונטיים לסוג הנבחר נשמרים כ־NULL.
- `processes` — קבוצות מערכות, כולל תיאור, סטטוס וזמן הרצה אחרון.
- `process_systems` — קשר וסדר התצוגה של מערכות בתהליך.
- `process_pod_selections` — בחירת Pods ספציפיים פר-תהליך (לפי שם ה-Pod המקורי). העמודה `display_name` שבטבלה זו **מיושנת ואינה בשימוש** — היא נשארת לצורכי תאימות/מיגרציה בלבד.
- `pod_version_states` — מצב הגרסה האחרון הידוע לכל Pod במערכת OpenShift, וכן `display_name` — שם התצוגה שמנהל מקצה ל-Pod. שם התצוגה הוא תכונה **גלובלית של ה-Pod** (מזוהה לפי `system_id` + שם ה-Pod המקורי) ואינו תלוי תהליך; `pod_name` נשאר המזהה הטכני לבדיקות ולבחירות.
- `version_check_runs` — רשומה אחת לכל הפעלה של בדיקת גרסאות.
- `version_history` — תוצאה לכל מערכת בהרצה, כולל snapshots ומשך הבדיקה.
- `users` — משתמשים ותפקידים (`viewer`/`operator`/`admin`), סיסמה מוצפנת כ-hash.
- `automation_settings` — שורה יחידה: תדירות הבדיקה האוטומטית הנוכחית.
- `notifications` / `notification_reads` — התראות מערכת (כשל בדיקה אוטומטית, איחור אימות SA) ומצב קריאה אישי לכל משתמש.

ה־snapshots שומרים את שם המערכת, תת־המערכת וסוג החיבור כפי שהיו בזמן הבדיקה. לכן ההיסטוריה נשמרת גם לאחר שינוי שם או מחיקת מערכת.

עדכוני סכמה מוחלים אוטומטית בהפעלה מקובצי `migrations/*.sql` (לפי סדר שמות הקבצים) ונרשמים בטבלת `schema_migrations`. מסד חדש נוצר ישירות בסכמה העדכנית. פירוט נוהל השדרוג: `docs/OPERATIONS.md` סעיף 9. אם לאחר העדכונים הסכמה עדיין אינה תואמת (מסד פיתוח ישן מאוד), היישום יציג הודעה להרצת כלי האיפוס — אין להריץ איפוס על מסד שמכיל מידע שצריך לשמור.

## Docker Compose (הרצה בקונטיינר)

הקובץ `compose.yml` הוא **דוגמה** לבדיקה מקומית ולתיעוד עבור DevOps — אין זו פריסת ייצור. סביבת הייצור, האחסון המתמיד האמיתי, הסודות והרשת מסופקים על ידי DevOps.

נתיב מסד הנתונים נשלט על ידי משתנה הסביבה `ATLAS_DATABASE_PATH`:

- **פיתוח מקומי (Windows):** כאשר `ATLAS_DATABASE_PATH` אינו מוגדר, ATLAS ממשיך להשתמש ב־`instance/app.db` בדיוק כמו היום. אין שינוי בהתנהגות הפיתוח.
- **בתוך Docker:** `compose.yml` מגדיר `ATLAS_DATABASE_PATH=/data/app.db` ומחבר volume מתמיד ל־&lrm;`/data`, כך שהמסד נשמר בין הפעלות מחדש ובנייה מחדש של הקונטיינר. תיקיית האב (&lrm;`/data`) נוצרת אוטומטית על ידי היישום בהפעלה.

בנייה והפעלה:

</div>

```bash
docker compose up --build -d     # בנייה והרצה ברקע
docker compose up --build        # בנייה והרצה בחזית (Ctrl+C לעצירה)
```

<div dir="rtl">

מעקב אחר לוגים:

</div>

```bash
docker compose logs -f           # מעקב שוטף אחר פלט היישום (Ctrl+C ליציאה מהמעקב)
```

<div dir="rtl">

עצירה:

</div>

```bash
docker compose down              # עצירה; ה־volume atlas-data נשמר
docker compose down -v           # עצירה ומחיקת ה־volume (מוחק את המסד)
```

<div dir="rtl">

היישום זמין ב־`http://localhost:5000`. סודות (למשל `ATLAS_SECRET_KEY`, `ATLAS_ADMIN_PASSWORD`) נטענים מקובץ &lrm;`.env` מקומי אם קיים — יש להעתיק תחילה את &lrm;`.env.example` ל־&lrm;`.env` ולערוך.

### שני מסלולי אספקה: בנייה מול אימג' מוכן

בנייה של האימג' (`docker compose up --build`) מורידה פעם אחת את בסיס פייתון (Docker Hub), את החבילות (PyPI) ואת הפונט (Debian). **רק שלב הבנייה דורש אינטרנט** — לאחר שהאימג' נבנה הוא מכיל הכל ורץ ללא רשת. לכן יש שני מסלולים:

1. **בנייה בסביבת היעד (יש גישה לאינטרנט):** מריצים `docker compose up --build -d` ביעד. Docker מוריד הכל פעם אחת ובונה מקומית.

2. **אימג' מוכן לרשת מבודדת (ללא אינטרנט ביעד):** בונים את האימג' במחשב מחובר, מייצאים לקובץ אחד, מעבירים, וטוענים ביעד. חבילת המסירה כוללת אימג' מוכן כזה: `atlas_image.tar.gz`.

</div>

   <pre dir="ltr"><code># (במחשב מחובר — כך נוצר הקובץ שכבר מצורף)
docker save atlas:1.0.0 | gzip &gt; atlas_image.tar.gz

# ביעד המבודד:
docker load -i atlas_image.tar.gz     # טוען את האימג' atlas:1.0.0
docker compose up --no-build -d       # מריץ בלי לבנות — אפס גישה לאינטרנט</code></pre>

<div dir="rtl">

   `compose.yml` מגדיר `image: atlas:1.0.0`, ולכן &lrm;`--no-build` משתמש באימג' הטעון ישירות. אם היעד מחובר לאינטרנט אפשר תמיד לבנות מחדש מהמקור עם &lrm;`--build`.

### מה DevOps צריך לעשות בפריסה

- לספק אחסון מתמיד אמיתי ולחבר אותו לנקודת עגינה בקונטיינר (בדוגמה &lrm;`/data`; ה־volume בפועל, bind mount / network volume / PVC, נקבע בסביבת הפריסה).
- להגדיר `ATLAS_DATABASE_PATH` כך שיצביע לנתיב בתוך אותו אחסון (למשל &lrm;`/data/app.db`).
- להזרים את הסודות (`ATLAS_SECRET_KEY`, `ATLAS_ADMIN_PASSWORD`, `ATLAS_ENCRYPTION_KEY`) כמשתני סביבה — לא דרך קובץ בתוך האימג'.
- אופציונלי: להגדיר `ATLAS_BACKUP_DIR` לנתיב בתוך האחסון המתמיד (למשל &lrm;`/data/backups`) כדי לשמר גם את גיבויי המסד; אחרת ברירת המחדל היא &lrm;`<תיקיית המסד>/backups`, כלומר &lrm;`/data/backups` — שהוא כבר מתמיד בדוגמה זו.

היישום עצמו אינו יוצר, מעביר או מוחק את מסד הפיתוח `instance/app.db`; הוא רק מסוגל להשתמש בנתיב אחר כאשר `ATLAS_DATABASE_PATH` מבוקש.

## איפוס מסד פיתוח ונתוני demo

איפוס אינטראקטיבי של `instance/app.db`:

</div>

```powershell
.\tools\reset_dev_db.ps1
```

<div dir="rtl">

איפוס וטעינת מערכות, תהליכים, קשרים, הרצות והיסטוריה לדוגמה:

</div>

```powershell
.\tools\reset_dev_db.ps1 -SeedDemo
```

<div dir="rtl">

לאוטומציה מקומית בלבד ניתן להוסיף &lrm;`-Force` כדי לדלג על הקלדת `RESET`. הכלי אינו מופעל אוטומטית.

ניתן לטעון demo למסד חדש קיים בלי למחוק אותו:

</div>

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_data.py
```

<div dir="rtl">

ה־seed הוא idempotent ואינו משכפל את נתוני ההדגמה שלו. הוא יוצר שש
מערכות ראשיות, מצבי Pod עבור `SystemB_1` ו־`SystemB_2`, בחירות Pod
לדוגמה עבור תהליך הרגרסיה, וכן התראות לדוגמה. כתובות ופרטי החיבור הם
placeholders בלבד ואינם מיועדים להפעלה מול מערכות אמיתיות.

כדי לראות שמערכת ההתראות עובדת **על מסד קיים, בלי להוסיף מערכות הדגמה**:

</div>

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_notifications.py
```

<div dir="rtl">

הסקריפט זורע התראות לדוגמה בלבד (מכל סוג וחומרה, כולל אחת נקראה ואחת
שטופלה) על המערכות שכבר קיימות במסד; &lrm;`--remove` מסיר אותן. פירוט:
`docs/OPERATIONS.md` סעיף 5.

להסרת כל נתוני ההדגמה ולאיפוס מסד הפיתוח:

</div>

```powershell
.\tools\reset_dev_db.ps1 -Force
```

<div dir="rtl">

האיפוס מוחק גם את מצבי ה־Pod ובחירות ה־Pod. כדי לאפס ולטעון אותם מחדש
בפעולה אחת השתמשו ב־&lrm;`-Force -SeedDemo`.

## תהליך עבודה בפיתוח

1. צרו &lrm;`.venv` והתקינו את `requirements.txt`.
2. העתיקו את &lrm;`.env.example` ל־&lrm;`.env` והגדירו סודות מקומיים.
3. לאחר שינוי סכמה בתקופת הפיתוח, הריצו `reset_dev_db.ps1`.
4. לפי הצורך הוסיפו &lrm;`-SeedDemo` לבדיקת המסכים עם נתונים.
5. הריצו את כל הבדיקות לפני הזנת מערכות אמיתיות.
6. אל תכניסו ל־Git או ל־ZIP את &lrm;`.env`, &lrm;`.venv` או `instance/app.db`.

## סוגי בדיקה

- `SSH_COMMAND` — פקודת SSH, כולל פורט ניתן להגדרה; ברירת המחדל היא 22.
- `URL_VERSION` — קריאת URL עם אימות SSL ניתן להגדרה.
- `LOCAL_FOLDER_VERSION` — בחירת תיקיית הגרסה החדשה ביותר.
- `OPENSHIFT_PODS` — הרצת פקודה ב־Pods עם אימות SSL ניתן להגדרה.

Parser נתמך: `PLAIN`, נתיב JSON כגון `JSON:build.version`, או ביטוי רגולרי כגון `REGEX:version=(\S+)`.

## ייצוא PDF בעברית

Atlas משתמש ב־`python-bidi` לתצוגת RTL ומחפש גופן TrueType עברי לפי הסדר הבא:

1. הנתיב שהוגדר ב־`ATLAS_PDF_FONT_PATH`.
2. `Backend/static/fonts/DejaVuSans.ttf`.
3. `Frontend/static/fonts/DejaVuSans.ttf`.
4. Arial או David המותקנים ב־Windows.
5. DejaVu Sans המותקן ב־Linux.

לדוגמה:

</div>

```dotenv
ATLAS_PDF_FONT_PATH=C:\Atlas\fonts\DejaVuSans.ttf
```

<div dir="rtl">

אם לא נמצא גופן מתאים, הייצוא נעצר עם הודעה ברורה במקום ליצור PDF עם עברית שבורה. ברשת מבודדת יש לכלול את חבילת `python-bidi` ב־`wheelhouse` ואת קובץ הגופן המקומי במסירה.

## פריסה ברשת מבודדת

במחשב מחובר בעל אותה גרסת Python וארכיטקטורה:

</div>

```powershell
py -3 -m pip download --only-binary=:all: --dest wheelhouse -r requirements.txt
```

<div dir="rtl">

העבירו את קוד המקור ואת `wheelhouse` למחשב המבודד:

</div>

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements.txt
Copy-Item .env.example .env
```

<div dir="rtl">

ערכו את &lrm;`.env`, ולאחר מכן הפעילו `start_atlas.bat`. בפריסה ארגונית יש להריץ את factory בשם `Backend.app:create_app` באמצעות שרת WSGI מאושר בארגון, מאחורי בקרת גישה וחומת אש — **אך תמיד כתהליך יחיד** (thread-ים מרובים תקינים, workers/processes מרובים אינם; ראו `docs/OPERATIONS.md` §1.2).

## בדיקות

</div>

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

<div dir="rtl">

הבדיקות מכסות validation לכל סוג חיבור, nullability, הרשאות לפי תפקיד (viewer/operator/admin), אי־חשיפת סודות, שמירת סודות בעדכון ריק, seed idempotent, בדיקה לפי תהליך, סדר מערכות, `version_check_runs` ו-snapshots, מיגרציות סכמה, אוטומציה מבוססת-DB, אימות SA, מערכת התראות (dedup, קריאה אישית, טיפול משותף), ושדות תיאור מרובי-שורות כולל ייצוא Excel/PDF. פירוט מלא לצורך Smoke Test ידני לפני Release: `docs/SMOKE_TEST_CHECKLIST.md`.

הערה: בדיקות ההתנהגות של קוד ה-JavaScript (`tests/test_frontend_*.py`) דורשות Node.js מותקן ומדולגות בלעדיו (עם הודעת skip). Node נדרש לבדיקות בלבד — האפליקציה עצמה רצה ללא Node.

### בדיקות דפדפן (אופציונלי, TEST-05)

`tests/test_e2e_ui.py` מריץ שרת Waitress אמיתי מול מסד זמני ובודק אותו בדפדפן אמיתי (Playwright) — זה מה שתופס באגי אינטראקציה רב-שלביים ובעיות CSS שלא ניתן לזהות מקריאת קובץ ה-CSS בלבד. להפעלתן:

</div>

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

<div dir="rtl">

בלי ההתקנה הזו הבדיקות האלה מדלגות על עצמן ושאר החבילה רצה כרגיל. **אין להתקין את `requirements-dev.txt` על שרת הייצור** — `requirements.txt` הוא רשימת ההתקנה לייצור, ו-Playwright אינו נדרש להרצת האפליקציה.

## הכנת ZIP למסירה

אין לכלול במסירה:

- &lrm;`.venv`
- &lrm;`.env`
- `instance/app.db` או כל קובץ &lrm;`*.db`
- תיקיות &lrm;`__pycache__`
- קובצי &lrm;`*.pyc`
- קובצי ייצוא שנוצרו

יש להשאיר את `instance/.gitkeep` ואת `Backend/exports/.gitkeep`. מסד `instance/app.db` נוצר אוטומטית בהפעלה הראשונה.

</div>