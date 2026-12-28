# BARIO MUSIC — API مستقل

## التشغيل

```bash
cd voi
pip install -r requirements.txt
export MUSIC_API_PORT=8080
python music_api.py
```

## الأوامر

### تشغيل أغنية
`GET /play?team_code=123456&query=song%20name&lyrics=on`

- `team_code`: كود السكواد الرقمي.
- كل طلب `/play` يحجز حساباً مستقلاً؛ يمكن تشغيل عدة طلبات على نفس كود السكواد إذا توفرت حسابات حرة.
- `query`: اسم الأغنية أو رابطها.
- `lyrics`: يقبل `on` أو `off`. يتم استقبال الخيار حالياً، لكن جلب/عرض الكلمات غير مطبق في `music_player.py`.

مثال:
```bash
curl --get "http://127.0.0.1:8080/play" --data-urlencode "team_code=123456" --data-urlencode "query=song name" --data-urlencode "lyrics=on"
```

### إيقاف جلسات سكواد
`GET /stop?team_code=123456` يوقف كل جلسات الموسيقى المرتبطة بهذا الكود.

مثال:
```bash
curl --get "http://127.0.0.1:8080/stop" --data-urlencode "team_code=123456"
```

### حالة جلسة
`GET /status?team_code=123456`

### فحص الخدمة
`GET /healthz`

## ملاحظات
- تم حذف `MUSIC_API_KEY` والتحقق من الهيدر؛ endpoints متاحة بدون مصادقة لأي شخص يصل إلى الخدمة. لا تعرض المنفذ للإنترنت العام دون حماية على مستوى الشبكة أو reverse proxy.
- كود السكواد يجب أن يكون أرقاماً فقط، مثل `123456`. المثال `ABC_123` لا يطابق التحقق الموجود في محرك المشروع.
- الحساب يغادر السكواد بعد بدء الأغنية، ويبقى اتصال الصوت حتى نهاية المقطع ثم يتحرر الحساب.
- يعاد تسجيل دخول الحسابات كل ساعتين عندما تكون غير محجوزة؛ إذا كان الحساب يشغل طلباً، يؤجل التجديد حتى ينتهي.
- `lyrics=on` لا يجلب الكلمات حالياً؛ المحرك لا يحتوي ميزة lyrics.
- لا تشارك `music_accounts.json` أو `cookies.txt` علناً.
