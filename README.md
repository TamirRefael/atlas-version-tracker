# Atlas

Atlas היא מערכת פנימית ומקומית לניהול קבוצות מערכות, בדיקת גרסאות ושמירת היסטוריה. הממשק בעברית וב־RTL וכל נכסי ה־CSS וה־JavaScript מקומיים — אין שימוש ב־CDN, בענן, ב־Node.js או ב־React.

## דרישות

- Windows 10/11 או Windows Server.
- Python 3.10 ומעלה.
- גישה רק ליעדי SSH, URL או OpenShift הנדרשים.

## התקנה נקייה

מתיקיית הפרויקט:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

ערכו את `.env` לפני ההפעלה. לאחר מכן:

```powershell
.\start_atlas.bat
```

היישום זמין כברירת מחדל בכתובת `http://127.0.0.1:5000`.

## הגדרת `.env`

Atlas טוען אוטומטית קובץ `.env` מתיקיית הפרויקט. הקובץ מכיל זוגות פשוטים במבנה `KEY=VALUE`; אין להכניס אותו ל־ZIP או למערכת ניהול גרסאות.

הגדרות נדרשות לפריסה:

```dotenv
ATLAS_SECRET_KEY=מפתח-ארוך-ואקראי-לחתימת-session
ATLAS_ADMIN_PASSWORD=סיסמת-מנהל-חזקה
```

אין סיסמת מנהל ברירת מחדל. אם `ATLAS_ADMIN_PASSWORD` חסר, כניסת המנהל חסומה ומוצגת הודעה בעברית. ניתן לייצר מפתח Session באמצעות:

```powershell
py -3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

הגדרות נוספות:

| משתנה | ברירת מחדל | משמעות |
|---|---:|---|
| `ATLAS_ENCRYPTION_KEY` | ריק | מפתח להצפנת סיסמאות ו־Tokens במסד (מומלץ מאוד) |
| `ATLAS_ADMIN_SESSION_MINUTES` | `30` | תוקף Session מנהל |
| `ATLAS_REQUEST_TIMEOUT` | `15` | timeout לבדיקות רשת |
| `ATLAS_CHECK_CACHE_SECONDS` | `20` | חלון זמן לשימוש בתוצאת בדיקה אחרונה |
| `ATLAS_SSH_STRICT_HOST_KEYS` | `false` | ‏`false` מקבל שרתי SSH לא מוכרים אוטומטית (כמו הסקריפטים המקוריים); `true` דורש known hosts |
| `ATLAS_HOST` | `127.0.0.1` | כתובת ההאזנה; `0.0.0.0` לחשיפה לרשת |
| `ATLAS_PORT` | `5000` | פורט היישום |
| `ATLAS_HTTPS` | `false` | Secure cookie; להפעיל רק כאשר האתר מוגש ב־HTTPS |
| `ATLAS_AUTO_CHECK_MINUTES` | `0` | בדיקת גרסאות אוטומטית לכל המערכות הפעילות, בדקות (0 = כבוי) |
| `ATLAS_MAX_CONCURRENT_CHECKS` | `4` | מספר בדיקות סינכרוניות מקביליות; מעבר לכך מוחזר 429 |
| `ATLAS_MAX_REQUEST_KB` | `10240` | תקרת גודל בקשה ב-KB (מעבר לכך מוחזר 413) |
| `ATLAS_HISTORY_PAGE_LIMIT` | `1000` | ברירת מחדל לעמוד היסטוריה / רשימת הרצות (`?limit=` לשינוי) |
| `ATLAS_DB_BACKUP_KEEP` | `14` | מספר גיבויי מסד שנשמרים (0 = כבוי) |
| `ATLAS_DB_BACKUP_INTERVAL_HOURS` | `24` | גיבוי תקופתי בזמן ריצה, בשעות (0 = רק בהפעלה) |
| `ATLAS_BACKUP_DIR` | ריק | תיקיית יעד לגיבויים; ריק = `instance/backups`, מומלץ כונן אחר |
| `ATLAS_THREADS` | `8` | ‏threads של שרת הייצור (waitress) |

היישום רץ בייצור עם שרת ה־WSGI ‏waitress (מותקן מ־`requirements.txt`).
לוג ריצה נכתב ל־`instance/atlas.log` (קובץ מתגלגל), ובכל הפעלה נשמר גיבוי
של המסד ב־`instance/backups`. פירוט תפעולי מלא: `docs/OPERATIONS.md`.

## הצפנת סודות

כאשר `ATLAS_ENCRYPTION_KEY` מוגדר, ערכי `password` ו־`token` חדשים מוצפנים ב־Fernet לפני שמירתם. הערכים המפוענחים זמינים רק לשכבת שירותי החיבור ואינם מוחזרים ל־Frontend או ל־API.

יצירת מפתח:

```powershell
py -3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

העתיקו את התוצאה ל־`.env`:

```dotenv
ATLAS_ENCRYPTION_KEY=המפתח-שנוצר
```

יש לגבות את המפתח במקום מאובטח ונפרד. אובדן המפתח ימנע פענוח סודות קיימים, והחלפתו ללא הזנה מחדש של הסודות תגרום לכשל בבדיקות החיבור. מערכות ישנות ששמרו ערכים גלויים יוצפנו כאשר הסוד מוזן ונשמר מחדש.

## הרשאות ואבטחה

- יצירה, עריכה ומחיקה של מערכות דורשות Session מנהל.
- יצירה, עריכה, מחיקה ושכפול של תהליכים דורשות Session מנהל.
- רשימת הסקריפטים זמינה למנהל בלבד.
- לאחר חמישה ניסיונות כניסה כושלים, המקור נחסם לחמש דקות.
- סיסמאות ו־Tokens לעולם אינם מוחזרים בתגובות API.
- שדה סוד ריק בעריכה משאיר את הערך הקודם ללא שינוי.
- אימות SSL פעיל כברירת מחדל. יש להשביתו בהגדרת מערכת רק במעבדה פנימית שבה אין תעודה תקינה.
- חיבור SSH מקבל כברירת מחדל שרתים לא מוכרים אוטומטית (בהתאם להתנהגות סקריפטי הבדיקה המקוריים). להקשחה יש להגדיר `ATLAS_SSH_STRICT_HOST_KEYS=true` ולטעון את מפתחות השרתים ל־known hosts.

מסד SQLite והסודות שבו מוגנים גם באמצעות הרשאות NTFS על תיקיית Atlas. מומלץ להגביל את הגישה לחשבון השירות בלבד.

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

- `systems` — הגדרות מערכת. שדות חיבור שאינם רלוונטיים לסוג הנבחר נשמרים כ־NULL.
- `processes` — קבוצות מערכות, כולל תיאור, סטטוס וזמן הרצה אחרון.
- `process_systems` — קשר וסדר התצוגה של מערכות בתהליך.
- `version_check_runs` — רשומה אחת לכל הפעלה של בדיקת גרסאות.
- `version_history` — תוצאה לכל מערכת בהרצה, כולל snapshots ומשך הבדיקה.

ה־snapshots שומרים את שם המערכת, תת־המערכת וסוג החיבור כפי שהיו בזמן הבדיקה. לכן ההיסטוריה נשמרת גם לאחר שינוי שם או מחיקת מערכת.

עדכוני סכמה מוחלים אוטומטית בהפעלה מקובצי `migrations/*.sql` (לפי סדר שמות הקבצים) ונרשמים בטבלת `schema_migrations`. מסד חדש נוצר ישירות בסכמה העדכנית. פירוט נוהל השדרוג: `docs/OPERATIONS.md` סעיף 7. אם לאחר העדכונים הסכמה עדיין אינה תואמת (מסד פיתוח ישן מאוד), היישום יציג הודעה להרצת כלי האיפוס — אין להריץ איפוס על מסד שמכיל מידע שצריך לשמור.

## Docker Compose (הרצה בקונטיינר)

הקובץ `compose.yml` הוא **דוגמה** לבדיקה מקומית ולתיעוד עבור DevOps — אין זו פריסת ייצור. סביבת הייצור, האחסון המתמיד האמיתי, הסודות והרשת מסופקים על ידי DevOps.

נתיב מסד הנתונים נשלט על ידי משתנה הסביבה `ATLAS_DATABASE_PATH`:

- **פיתוח מקומי (Windows):** כאשר `ATLAS_DATABASE_PATH` אינו מוגדר, ATLAS ממשיך להשתמש ב־`instance/app.db` בדיוק כמו היום. אין שינוי בהתנהגות הפיתוח.
- **בתוך Docker:** `compose.yml` מגדיר `ATLAS_DATABASE_PATH=/data/app.db` ומחבר volume מתמיד ל־`/data`, כך שהמסד נשמר בין הפעלות מחדש ובנייה מחדש של הקונטיינר. תיקיית האב (`/data`) נוצרת אוטומטית על ידי היישום בהפעלה.

בנייה והפעלה:

```bash
docker compose up --build -d     # בנייה והרצה ברקע
docker compose up --build        # בנייה והרצה בחזית (Ctrl+C לעצירה)
```

מעקב אחר לוגים:

```bash
docker compose logs -f           # מעקב שוטף אחר פלט היישום (Ctrl+C ליציאה מהמעקב)
```

עצירה:

```bash
docker compose down              # עצירה; ה־volume atlas-data נשמר
docker compose down -v           # עצירה ומחיקת ה־volume (מוחק את המסד)
```

היישום זמין ב־`http://localhost:5000`. סודות (למשל `ATLAS_SECRET_KEY`, `ATLAS_ADMIN_PASSWORD`) נטענים מקובץ `.env` מקומי אם קיים — יש להעתיק תחילה את `.env.example` ל־`.env` ולערוך.

### שני מסלולי אספקה: בנייה מול אימג' מוכן

בנייה של האימג' (`docker compose up --build`) מורידה פעם אחת את בסיס פייתון (Docker Hub), את החבילות (PyPI) ואת הפונט (Debian). **רק שלב הבנייה דורש אינטרנט** — לאחר שהאימג' נבנה הוא מכיל הכל ורץ ללא רשת. לכן יש שני מסלולים:

1. **בנייה בסביבת היעד (יש גישה לאינטרנט):** מריצים `docker compose up --build -d` ביעד. Docker מוריד הכל פעם אחת ובונה מקומית.

2. **אימג' מוכן לרשת מבודדת (ללא אינטרנט ביעד):** בונים את האימג' במחשב מחובר, מייצאים לקובץ אחד, מעבירים, וטוענים ביעד. חבילת המסירה כוללת אימג' מוכן כזה: `atlas_image.tar.gz`.

   ```bash
   # (במחשב מחובר — כך נוצר הקובץ שכבר מצורף)
   docker save atlas:1.0.0 | gzip > atlas_image.tar.gz

   # ביעד המבודד:
   docker load -i atlas_image.tar.gz     # טוען את האימג' atlas:1.0.0
   docker compose up --no-build -d       # מריץ בלי לבנות — אפס גישה לאינטרנט
   ```

   `compose.yml` מגדיר `image: atlas:1.0.0`, ולכן `--no-build` משתמש באימג' הטעון ישירות. אם היעד מחובר לאינטרנט אפשר תמיד לבנות מחדש מהמקור עם `--build`.

### מה DevOps צריך לעשות בפריסה

- לספק אחסון מתמיד אמיתי ולחבר אותו לנקודת עגינה בקונטיינר (בדוגמה `/data`; ה־volume בפועל, bind mount / network volume / PVC, נקבע בסביבת הפריסה).
- להגדיר `ATLAS_DATABASE_PATH` כך שיצביע לנתיב בתוך אותו אחסון (למשל `/data/app.db`).
- להזרים את הסודות (`ATLAS_SECRET_KEY`, `ATLAS_ADMIN_PASSWORD`, `ATLAS_ENCRYPTION_KEY`) כמשתני סביבה — לא דרך קובץ בתוך האימג'.
- אופציונלי: להגדיר `ATLAS_BACKUP_DIR` לנתיב בתוך האחסון המתמיד (למשל `/data/backups`) כדי לשמר גם את גיבויי המסד; אחרת ברירת המחדל היא `<תיקיית המסד>/backups`, כלומר `/data/backups` — שהוא כבר מתמיד בדוגמה זו.

היישום עצמו אינו יוצר, מעביר או מוחק את מסד הפיתוח `instance/app.db`; הוא רק מסוגל להשתמש בנתיב אחר כאשר `ATLAS_DATABASE_PATH` מבוקש.

## איפוס מסד פיתוח ונתוני demo

איפוס אינטראקטיבי של `instance/app.db`:

```powershell
.\tools\reset_dev_db.ps1
```

איפוס וטעינת מערכות, תהליכים, קשרים, הרצות והיסטוריה לדוגמה:

```powershell
.\tools\reset_dev_db.ps1 -SeedDemo
```

לאוטומציה מקומית בלבד ניתן להוסיף `-Force` כדי לדלג על הקלדת `RESET`. הכלי אינו מופעל אוטומטית.

ניתן לטעון demo למסד חדש קיים בלי למחוק אותו:

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_data.py
```

ה־seed הוא idempotent ואינו משכפל את נתוני ההדגמה שלו. הוא יוצר שש
מערכות ראשיות, מצבי Pod עבור `SystemB_1` ו־`SystemB_2`, ובחירות Pod
לדוגמה עבור תהליך הרגרסיה. כתובות ופרטי החיבור הם placeholders בלבד
ואינם מיועדים להפעלה מול מערכות אמיתיות.

להסרת כל נתוני ההדגמה ולאיפוס מסד הפיתוח:

```powershell
.\tools\reset_dev_db.ps1 -Force
```

האיפוס מוחק גם את מצבי ה־Pod ובחירות ה־Pod. כדי לאפס ולטעון אותם מחדש
בפעולה אחת השתמשו ב־`-Force -SeedDemo`.

## תהליך עבודה בפיתוח

1. צרו `.venv` והתקינו את `requirements.txt`.
2. העתיקו את `.env.example` ל־`.env` והגדירו סודות מקומיים.
3. לאחר שינוי סכמה בתקופת הפיתוח, הריצו `reset_dev_db.ps1`.
4. לפי הצורך הוסיפו `-SeedDemo` לבדיקת המסכים עם נתונים.
5. הריצו את כל הבדיקות לפני הזנת מערכות אמיתיות.
6. אל תכניסו ל־Git או ל־ZIP את `.env`, `.venv` או `instance/app.db`.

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

```dotenv
ATLAS_PDF_FONT_PATH=C:\Atlas\fonts\DejaVuSans.ttf
```

אם לא נמצא גופן מתאים, הייצוא נעצר עם הודעה ברורה במקום ליצור PDF עם עברית שבורה. ברשת מבודדת יש לכלול את חבילת `python-bidi` ב־`wheelhouse` ואת קובץ הגופן המקומי במסירה.

## פריסה ברשת מבודדת

במחשב מחובר בעל אותה גרסת Python וארכיטקטורה:

```powershell
py -3 -m pip download --only-binary=:all: --dest wheelhouse -r requirements.txt
```

העבירו את קוד המקור ואת `wheelhouse` למחשב המבודד:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements.txt
Copy-Item .env.example .env
```

ערכו את `.env`, ולאחר מכן הפעילו `start_atlas.bat`. בפריסה ארגונית יש להריץ את factory בשם `Backend.app:create_app` באמצעות שרת WSGI מאושר בארגון, מאחורי בקרת גישה וחומת אש.

## בדיקות

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

הבדיקות מכסות validation לכל סוג חיבור, nullability, הרשאות מנהל, אי־חשיפת סודות, שמירת סודות בעדכון ריק, seed idempotent, בדיקה לפי תהליך, סדר מערכות, `version_check_runs` ו-snapshots.

הערה: בדיקות ההתנהגות של קוד ה-JavaScript (`tests/test_frontend_*.py`) דורשות Node.js מותקן ומדולגות בלעדיו (עם הודעת skip). Node נדרש לבדיקות בלבד — האפליקציה עצמה רצה ללא Node.

## הכנת ZIP למסירה

אין לכלול במסירה:

- `.venv`
- `.env`
- `instance/app.db` או כל קובץ `*.db`
- תיקיות `__pycache__`
- קובצי `*.pyc`
- קובצי ייצוא שנוצרו

יש להשאיר את `instance/.gitkeep` ואת `Backend/exports/.gitkeep`. מסד `instance/app.db` נוצר אוטומטית בהפעלה הראשונה.
