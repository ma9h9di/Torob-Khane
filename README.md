# ترب خانه

جست‌وجوی خانه برای خرید و اجاره، با مقایسه‌ی رهن و اجاره در یک عدد ماهانه.

روی کامپیوتر خودت: `python3 server.py` و بعد http://localhost:4173 — تست‌ها: `python3 -m unittest`

## راه‌اندازی آنلاین با داکر (سرور ابری آروان یا هر سرور لینوکس)

1. **سرور:** Ubuntu 24.04 با حداقل ۱ گیگابایت رم، ورود با کلید SSH، و نصب Docker همراه با افزونه‌ی Compose.
2. **فایروال:** فقط پورت‌های ۲۲، ۸۰ و ۴۴۳ باز باشن.
3. **دامنه:** یک رکورد A به IP سرور بده. برای گواهی HTTPS لازمه.
4. **فرستادن از مک:** `scp torob-khaneh-online.tar.gz ubuntu@IP:`
5. **روی سرور:**
   ```
   mkdir torob-khaneh && tar xzf torob-khaneh-online.tar.gz -C torob-khaneh && cd torob-khaneh
   cp .env.example .env && nano .env      # دامنه و یک رمز حداقل ۱۰ حرفی
   sudo docker compose up -d --build
   ```
6. **ورود:** `https://دامنه‌ات`، نام کاربری هر چیزی، رمز همونی که نوشتی.

اگه Docker Hub از سرور باز نشد، آدرس mirror رو از مستندات میزبانت بردار و در `.env` جلوی `REGISTRY` بنویس.

| کار | دستور |
|---|---|
| خاموش کردن دیوار | در `.env` بنویس `SOURCES=kilid`، بعد `sudo docker compose up -d` |
| دیدن خطاها | `sudo docker compose logs --tail 50 app` |
| به‌روزرسانی | فایل جدید رو باز کن و دوباره `sudo docker compose up -d --build` |
| خاموش کردن کامل | `sudo docker compose down` |

قوانین دیوار استفاده‌ی خودکار رو اجازه نمی‌ده. لینک و رمز رو فقط به کسی بده که باید دمو رو ببینه.
