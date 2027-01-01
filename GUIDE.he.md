<div dir="rtl">

# מדריך התקנה וחיבור ל-Glide

**[English](README.md)**

הכירו את Glide: עוזר קולי ל-Windows שמפעיל את המחשב בשבילך. אומרים לו מה רוצים, בעברית או באנגלית, ו-Claude מסתכל על המסך, לוחץ ומקליד עד שזה גמור. יש גם אפליקציה לאנדרואיד ולאייפון שמראה את המסך, משמיעה את הצליל ושולטת במחשב מהטלפון.

> זה אב-טיפוס אישי. הוא באמת מזיז את העכבר ומקליד במחשב, אז כדאי להשגיח עליו בפעמים הראשונות.

## התקנה במחשב

### 1. מה צריך לפני

- מחשב עם Windows 10 או 11, ומיקרופון.
- מנוי Claude בתשלום (Pro ומעלה). Glide עובד דרך ההתחברות שלך ל-Claude, ואין מפתח API להזין.
- &rlm;[Python 3.13](https://www.python.org/downloads/windows/)
- &rlm;[Git for Windows](https://git-scm.com/downloads/win), להורדה וליצירת המפתח של החיבור לטלפון.
- כרטיס מסך של NVIDIA. הוא נחוץ לעברית טובה, ומאיץ את זיהוי הדיבור.

### 2. הורדה

פותחים PowerShell בתיקייה שבה רוצים את Glide, ומריצים:

<div dir="ltr">

```powershell
git clone https://github.com/doramelech/glide.git
cd glide
```

</div>

בלי Git: לוחצים בראש עמוד הרפוזיטורי על **Code** ואז **Download ZIP**, מחלצים, ופותחים PowerShell בתיקייה.

### 3. התקנת Claude Code והתחברות

<div dir="ltr">

```powershell
irm https://claude.ai/install.ps1 | iex
```

</div>

סוגרים את PowerShell, פותחים אותו שוב בתיקיית `glide`, ומתחברים:

<div dir="ltr">

```powershell
claude auth login
```

</div>

### 4. התקנת החלקים של Glide

<div dir="ltr">

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

</div>

עכשיו מורידים פעם אחת את מודלי הדיבור. הראשון שוקל בערך 0.5GB. השני מיועד לעברית, שוקל בערך 1.6GB, ועובד רק עם כרטיס NVIDIA.

<div dir="ltr">

```powershell
.venv\Scripts\hf.exe download Systran/faster-whisper-small
.venv\Scripts\hf.exe download ivrit-ai/whisper-large-v3-turbo-ct2
```

</div>

### 5. עברית ומהירות: כרטיסי NVIDIA

בלי כרטיס NVIDIA מדלגים על השלב הזה. Glide ישתמש אז במעבד ובמודל הקטן בלבד, שחלש בעברית.

זיהוי הדיבור צריך את cuBLAS ל-CUDA 12 ואת cuDNN 9. הדרכים להשיג אותם מופיעות [בעמוד של faster-whisper](https://github.com/SYSTRAN/faster-whisper#gpu). אם כבר מותקנת אצלך תוכנה עם PyTorch ל-CUDA 12, למשל ComfyUI, הקבצים נמצאים גם בתיקיית `torch\lib` שלה.

אם Windows לא מוצא אותם לבד, יוצרים בתיקיית `glide` קובץ בשם `settings.json` עם התיקייה שבה נמצא `cublas64_12.dll`. כל `\` נכתב פעמיים:

<div dir="ltr">

```json
{
  "cuda_dirs": ["C:\\path\\to\\torch\\lib"]
}
```

</div>

### 6. הפעלה

לוחצים פעמיים על **Start Glide.bat**. אייקון מופיע בראש המסך. כשכתוב **Ready**, אפשר לנסות "תפתח פנקס רשימות".

לחיצה על האייקון פותחת את הכפתורים העיקריים: מה נחשב לבקשה, המיקרופון ו-**Stop**. כל השאר נמצא שם תחת **Settings**. קודם כול בוחרים מה נחשב לבקשה:

- &rlm;**Name only**: רק אחרי "קלוד" או "גלייד".
- &rlm;**Smart**: Claude מחליט אם התכוונת אליו.
- &rlm;**Hears all** (ברירת המחדל): כל מה שאומרים.

במצב **Hears all** כל מה שהמיקרופון שומע נשלח ל-Claude כטקסט ונספר במנוי. כשיש אנשים בסביבה עדיף **Name only**.

בשורה הראשונה תחת **Settings** בוחרים שפה: **Auto detect** (ברירת המחדל, זיהוי אוטומטי), **English** או **עברית**. מי שמדבר רק בשפה אחת כדאי שיבחר בה, וכך Glide לא יתבלבל בין השפות. באפליקציה לאייפון אותה בחירה נמצאת מעל כפתור הדיבור.

במצב **Auto** (ברירת המחדל) הוא עובד לבד ושואל רק לפני צעדים מסוכנים, ובמצב **Ask first** הוא שואל לפני כל צעד. הכפתור שמחליף ביניהם נמצא גם הוא תחת **Settings**. כדי לעצור אותו בכל רגע אומרים "עצור" או לוחצים Esc פעמיים.

### קיצורים קוליים

משפט אחד יכול לעשות כמה דברים ברצף, בלי AI אלא אם מבקשים. אין קיצורים מוכנים מראש. כותבים אותם ב-`settings.json`, למשל:

<div dir="ltr">

```json
{
  "voice_shortcuts": [
    {
      "name": "Work",
      "say": ["start work mode", "תפעיל מצב עבודה"],
      "steps": [{ "open": "Notepad" }, { "open": "https://github.com" }]
    },
    {
      "name": "New note",
      "say": ["new note", "פתק חדש"],
      "steps": [{ "open": "Notepad" }, { "press": "ctrl+n" }, { "type": "To do today: " }]
    },
    {
      "name": "Music",
      "say": ["music time", "זמן מוזיקה"],
      "steps": [{ "open": "Spotify" }, { "ask": "play some quiet jazz" }]
    }
  ]
}
```

</div>

- &rlm;`say`: כל המשפטים שמפעילים את הקיצור. צריך לומר את המשפט כולו, במילים האלה.
- &rlm;`steps`: הצעדים, לפי הסדר. אלה הסוגים:
  - &rlm;`open`: פותח תוכנה, בשם שלה בתפריט התחל, או כתובת אתר.
  - &rlm;`press`: לוחץ על מקש או על כמה מקשים יחד, למשל `ctrl+n`.
  - &rlm;`type`: מקליד את הטקסט.
  - &rlm;`wait`: מחכה מספר שניות, עד 60. כותבים מספר בלי מרכאות.
  - &rlm;`ask`: מעביר את ההמשך ל-Claude, כאילו אמרת את זה. רק בתור הצעד האחרון.

אחרי `open` הוא מחכה לחלון לפני שהוא לוחץ או מקליד. אם החלון לא הגיע, או שחלון אחר קפץ לפניו, הוא לא מקליד שם.

אפשר לערוך את הקיצורים גם כש-Glide פועל: שומרים את הקובץ, והמשפט הבא כבר משתמש בגרסה החדשה. כדי לנגן פלייליסט אחר, למשל, משנים את המילים אחרי `ask`. אם משהו בקיצור לא תקין, Glide אומר מה הבעיה ומדלג רק עליו. הגדרות אחרות בקובץ נקראות רק בהפעלה, ולכן סוגרים את Glide לפני שמשנים אותן. קיצור רץ בלי לשאול, גם במצב **Ask first**, אבל צעד מסוכן עדיין דורש אישור, למשל Enter בטרמינל. מה ש-`ask` מעביר ל-Claude עובד לפי הכללים הרגילים. "עצור" עוצר את הקיצור לפני הצעד הבא.

## חיבור הטלפון

החלק הזה מיועד לאנדרואיד 8 ומעלה. לאייפון יש [הסבר בהמשך](#אייפון).

1. **מתקינים את האפליקציה.** בטלפון פותחים את [הגרסה האחרונה](https://github.com/doramelech/glide/releases/latest), מורידים את `Glide.apk` ופותחים אותו. אנדרואיד יבקש פעם אחת לאשר התקנה משם.
2. **אותה רשת.** מחברים את הטלפון לאותו Wi-Fi של המחשב.
3. **מקבלים קוד.** במחשב לוחצים על האייקון של Glide, פותחים **Settings** ולוחצים על **Phone**. אם Windows שואל על חומת האש, מאשרים רשתות פרטיות. מופיע קוד של 8 תווים, שתקף ל-3 דקות.
4. **מקלידים את הקוד** באפליקציה ולוחצים **Connect**.

זהו. הטלפון נשאר מצומד למחשב, ומתחבר לבד בכל פעם שפותחים את האפליקציה.

**אם הטלפון לא מוצא את המחשב,** הסיבה הרגילה היא חומת האש. פותחים PowerShell **כמנהל** ומאשרים רק את הרשת שלך ואת Tailscale:

<div dir="ltr">

```powershell
netsh advfirewall firewall add rule name="Glide phone" dir=in action=allow protocol=TCP localport=47800 remoteip=localsubnet,100.64.0.0/10
netsh advfirewall firewall add rule name="Glide phone" dir=in action=allow protocol=UDP localport=47800 remoteip=localsubnet,100.64.0.0/10
```

</div>

כדי להסיר את שניהם:

<div dir="ltr">

```powershell
netsh advfirewall firewall delete rule name="Glide phone"
```

</div>

### מחוץ לבית

1. מתקינים [Tailscale](https://tailscale.com/download) במחשב ובטלפון, ומתחברים בשניהם לאותו חשבון.
2. פותחים את האפליקציה של Glide פעם אחת בבית, כדי שתלמד את הכתובת של המחשב ב-Tailscale.
3. מכאן זה עובד מכל מקום, כל עוד Tailscale פועל.

כדי לחבר טלפון חדש כשלא בבית, מקלידים בשדה **PC address** את כתובת ה-Tailscale של המחשב (מתחילה ב-`100.`). לעולם לא פותחים את פורט 47800 לאינטרנט בנתב.

### אייפון

באייפון Glide הוא אפליקציית רשת שהמחשב שלך מגיש, ולכן אין מה לחפש ב-App Store. צריך iOS 16.4 ומעלה ו-Tailscale, גם בבית: Safari נותן גישה למיקרופון רק בחיבור עם תעודה אמיתית, ו-Tailscale מספק אותה.

1. מתקינים [Tailscale](https://tailscale.com/download) במחשב ובאייפון, ומתחברים בשניהם לאותו חשבון.
2. במחשב מריצים פעם אחת את הפקודה הבאה. בפעם הראשונה ייתכן שיופיע קישור לאישור HTTPS בחשבון. אחר כך מופיעה הכתובת של המחשב, שמסתיימת ב-`ts.net`.

<div dir="ltr">

```powershell
tailscale serve --bg 47801
```

</div>

3. במחשב לוחצים על האייקון של Glide, פותחים **Settings** ולוחצים על **Phone**. מופיע קוד.
4. באייפון פותחים את הכתובת ב-Safari, לוחצים על כפתור השיתוף ואז על **הוספה למסך הבית**.
5. פותחים את Glide ממסך הבית, מקלידים את הקוד ולוחצים **Connect**. אם הקוד פג, לוחצים שוב על **Phone**.

רק מכשירים ברשת ה-Tailscale שלך יכולים לפתוח את הכתובת. לא משתמשים ב-`tailscale funnel`, שפותח אותה לאינטרנט. שם המחשב שבכתובת מופיע ברשימות תעודות ציבוריות, אז אם השם פרטי, משנים אותו קודם ב-Tailscale.

### Apple Watch

מדברים אל השעון, Glide מבצע במחשב, ותשובה קצרה חוזרת לשעון. זה עובד דרך אפליקציית Shortcuts של Apple, אז אין מה להתקין. קודם צריך שהאפליקציה לאייפון תעבוד, והאייפון צריך להיות ליד השעון עם Tailscale פועל.

**1. מקבלים קוד.** באפליקציה באייפון לוחצים על **More**, אחר כך **Apple Watch** ואז **Make a code**, ומעתיקים אותו. הוא מוצג פעם אחת בלבד, ומי שמחזיק בו יכול להפעיל את Glide במחשב שלך. **Remove the watch** באותו מקום מבטל אותו.

**2. בונים את הקיצור Glide** באפליקציית Shortcuts באייפון, בסדר הזה. משתנים בוחרים מהרשימה, לא מקלידים.

1. &rlm;**Dictate Text**. באפשרויות שלו בוחרים את השפה שבה מדברים.
2. &rlm;**Random Number** בין 1 ל-999999999.
3. &rlm;**Get Contents of URL**: הכתובת שלך עם `/watch` בסוף, למשל `https://my-pc.tail1234.ts.net/watch`. באפשרויות קובעים:
   - &rlm;Method: **POST**
   - &rlm;Headers: אחד, המפתח הוא `Glide-Watch` והטקסט הוא הקוד
   - &rlm;Request Body: **JSON**, עם שלושה שדות **Text**: `do` הוא `ask`, `text` הוא המשתנה `Dictated Text`, ו-`once` הוא המשתנה `Random Number`
4. &rlm;**Set Variable** בשם `Reply` עם `Contents of URL`.
5. &rlm;**Repeat** 15 פעמים. כל מה שעד שלב 13 נכנס לתוכו.
6. &rlm;**Get Dictionary Value**: הערך של `more` מתוך `Reply`.
7. &rlm;**If** `Dictionary Value` **is** `yes`. שלבים 8 עד 12 נכנסים בין **If** ל-**Otherwise**.
8. &rlm;**Get Dictionary Value**: הערך של `doing` מתוך `Reply`. אחריו **If** שני: `Dictionary Value` **is** `ask`. בתוכו:
   - &rlm;**Get Dictionary Value**: הערך של `text` מתוך `Reply`
   - &rlm;**Choose from Menu**, כשהשאלה (Prompt) היא אותו `Dictionary Value`, עם שלוש אפשרויות: `Yes`, `No`, `Speak`
   - תחת **Yes**: פעולת **Text** עם `yes`, ואז **Set Variable** בשם `Answer`
   - תחת **No**: פעולת **Text** עם `no`, ואז **Set Variable** בשם `Answer`
   - תחת **Speak**: פעולת **Dictate Text**, ואז **Set Variable** בשם `Answer`. זה לשאלות כמו "איזה דן?"
9. אחרי ה-**End If** השני: **Get Dictionary Value** של `job` מתוך `Reply`, ואז **Set Variable** בשם `Job`.
10. &rlm;**Get Dictionary Value** של `question` מתוך `Reply`, ואז **Set Variable** בשם `Question`.
11. שוב **Get Contents of URL**, עם אותה כתובת, אותו Method ואותו Header. ב-JSON ארבעה שדות **Text**: `do` הוא `next`, ו-`job`, `question`, `answer` הם המשתנים `Job`, `Question`, `Answer`.
12. &rlm;**Set Variable** בשם `Reply` עם ה-`Contents of URL` החדש.
13. תחת **Otherwise**: **Get Dictionary Value** של `text` מתוך `Reply`, אחר כך **Show Result**, ואז **Stop This Shortcut**.
14. אחרי **End Repeat**: **Show Result** עם `Still working`. Glide ממשיך לבד.

**3. בונים את הקיצור Glide Stop:** **Get Contents of URL** כמו קודם, עם שדה JSON אחד: `do` הוא `stop`. אחר כך **Get Dictionary Value** של `text`, ו-**Show Result**.

**4. שמים אותם בשעון.** בכל קיצור לוחצים על **i** ומפעילים **Show on Apple Watch**. בשעון לוחצים לחיצה ארוכה על פני השעון, אחר כך **Edit**, מחליקים ל-Complications ובוחרים את הקיצור תחת Shortcuts. אם יש בשעון כפתור פעולה: **Settings**, **Action Button**, **Shortcut**.

- צעד מסוכן מחכה 60 שניות ל-**Yes** שלך. בלי אישור הוא לא מתבצע.
- כש-Glide סגור, השעון מציג "Glide is starting" ומפעיל אותו. מבקשים שוב אחרי כ-20 שניות. בשביל זה צריך את התוכנה הקטנה שבהמשך.
- תשובה ריקה אומרת שאף אחד לא ענה: המחשב כבוי או ישן, או ש-Glide והתוכנה הקטנה לא פועלים.
- לא משתפים את הקיצורים האלה, כי הקוד שלך בתוכם.

### להעיר את Glide מהטלפון

הפקודה הזאת מפעילה עם Windows תוכנה קטנה מאוד, שמחכה לטלפון כש-Glide סגור:

<div dir="ltr">

```powershell
powershell -ExecutionPolicy Bypass -File startup.ps1
```

</div>

עכשיו **Wake Glide** באפליקציה מפעיל את Glide, ו-**Make Glide dormant** בתפריט **More** סוגר אותו. המחשב צריך להיות דלוק ומחובר ל-Windows. כדי לבטל, מריצים את אותה פקודה עם `-Off` בסוף.

## בעיות נפוצות

- &rlm;**"Sign in to Claude first"**: מריצים `claude auth login`. Glide ממשיך לבד.
- &rlm;**"Claude Code is not installed"**: פותחים PowerShell חדש, בודקים ש-`claude --version` עובד, ומפעילים את Glide שוב.
- &rlm;**"Could not start" עם שם של מודל**: מריצים את שתי שורות ההורדה משלב 4.
- &rlm;**"GPU speech unavailable, using the processor"**: קובצי CUDA לא נמצאו. ראו שלב 5.
- **הוא לא שומע**: לוחצים על האייקון ובודקים שכתוב **Mic on**, ושבהגדרות הצליל של Windows נבחר המיקרופון הנכון.
- **הוא לא מצליח ללחוץ בתוכנה אחת**: היא פועלת כמנהל. מפעילים אותה רגיל.
- &rlm;**"I can't find your PC" בטלפון**: בודקים שזה אותו Wi-Fi, ואם כן מוסיפים את כללי חומת האש שלמעלה.
- &rlm;**"Glide does not know this watch"**: הקוד בקיצור חסר, שגוי או הוחלף. יוצרים קוד חדש באפליקציה באייפון ושמים אותו בכל הקיצורים.
- &rlm;**"That code is wrong or has run out"**: לוחצים שוב על **Phone** במחשב ומקבלים קוד חדש.
- &rlm;**"Git for Windows is needed once"**: מתקינים אותו ולוחצים שוב על **Phone**.

הקובץ `glide.log` מראה מה נשמע ומה נעשה. יש בו את המילים שלך, אז לא מפרסמים אותו.

## פרטיות

- הצליל מהמיקרופון הופך לטקסט במחשב שלך. הוא לא נשמר ולא נשלח ל-Claude.
- &rlm;Claude מקבל את הטקסט, צילומים של המסך הראשי ושמות של כפתורים וחלונות. מנהלי סיסמאות מוכרים נצבעים בשחור, ו-Glide מסרב להקליד בשדות סיסמה.
- החיבור לטלפון מוצפן, והצימוד דורש קוד חד-פעמי.
- &rlm;`phone-keys`, `settings.json`, `glide.log` ו-`logs` הם פרטיים, ו-git מתעלם מהם.

## תורמים

- &rlm;[doramelech](https://github.com/doramelech): התוכנה עצמה, ל-Windows ולאנדרואיד
- &rlm;[Daniel Haramati](https://github.com/DanielHaramati): האפליקציה לאייפון

## רישיון

הרישיון הוא [PolyForm Noncommercial 1.0.0](LICENSE.md). זה תקציר, והנוסח המלא באנגלית הוא הקובע:

- **מותר** להשתמש ב-Glide, לשנות ולהפיץ אותו בחינם לכל מטרה לא מסחרית, כמו שימוש אישי, תחביב, לימודים ומחקר.
- **חובה** לצרף לכל עותק, גם אם שונה, את הרישיון או קישור אליו, ואת שורת הקרדיט הזאת:

<div dir="ltr">

```text
Required Notice: Copyright 2026 doramelech (https://github.com/doramelech/glide)
```

</div>

- **אסור** להשתמש בו באופן מסחרי. כדי לבקש רשות, [פותחים issue](https://github.com/doramelech/glide/issues).
- התוכנה ניתנת כמו שהיא, בלי אחריות.

לתוכנות ולמודלים ש-Glide משתמש בהם יש רישיונות משלהם, והם מופיעים ב-[THIRD_PARTY.md](THIRD_PARTY.md).

</div>
