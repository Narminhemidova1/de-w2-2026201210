# Həftə 2: Çirkli datanın təmizlənməsi (ID: 2026201210)

## 1. İlkin tanıma
- Customers: 2238 sətir, 4 sütun. Orders: 61565 sətir, 5 sütun.
- Şübhəli məqamlar:
  1. 4 şəhər 11 fərqli formada yazılıb.
  2. amount minimum -513.88, maksimum 138685 (median 32.70).
  3. 355 dublikat sifariş və 28 dublikat customer_id var.

## 2. Altı keyfiyyət ölçüsü
| Ölçü | Tapılan problem |
|---|---|
| Tamlıq | 75 boş email, 213 boş və ya etibarsız məbləğ |
| Unikallıq | 28 dublikat müştəri, 355 dublikat sifariş |
| Düzgünlük | 298 sıfır və ya mənfi məbləğ; etibarsız tarix 0 (%d.%m.%Y formatı ilə yoxlanılıb) |
| Ardıcıllıq | 11 şəhər variantı, 4 status variantı, müxtəlif telefon formatları |
| Vaxtında olma | 130 sifarişin tarixi 2026-12-31-dən sonradır |
| Dəqiqlik | 97 sifarişin məbləği 1000-dən böyükdür |

Boş email-lər saxlanılıb, çünki analizdə istifadə olunmur.

## 3. Sətir sayları
Orders: başlanğıc 61565, son 59682.

| Addım | Atılan | Səbəb |
|---|---|---|
| Dublikat sifarişlər | 355 | Bir order_id bir sifarişdir |
| Boş/etibarsız məbləğ | 213 | Gəlir hesablamaq mümkün deyil |
| Sıfır/mənfi məbləğ | 294 | Sifariş məbləği müsbət olmalıdır |
| Gələcək tarix | 128 | Dövrdən kənardır |
| Ekstremal məbləğ | 97 | Daxiletmə səhvi kimi qəbul edilib |
| Müştərisi tapılmayan | 796 | Şəhəri müəyyən etmək mümkün deyil |

İlkin yoxlamadakı 298 və 130 ilə buradakı 294 və 128 arasındakı fərq o sətirlərin əvvəlki addımlarda artıq silinməsidir.

Customers: 2238 -> 2210 (28 dublikat). Tam jurnal: cleaning_log.csv.

## 4. Birləşdirmə
merge(how="left", validate="many_to_one", indicator=True) istifadə edilib. Əvvəlcə müştəri dublikatları silinib. 796 sifarişin müştərisi tapılmadı və onlar analizdən çıxarıldı.

## 5. Analitika
- Şəhər × ay pivot: yalnız completed sifarişlər, 4 şəhər × 12 ay = 48 qrup (main.py çıxışında).
- 1-ci və 2-ci sifariş arasındakı günlərin medianı: 9 gün.
- Ən yüksək gəlir: 2026-03, BAKI, 32247.11.

## 6. Outlier qərarı
IQR yuxarı həddi 112.06-dır və 3963 sətir ondan böyükdür. Onların hamısını silmək real böyük sifarişləri də atardı. Təmizlənmiş datada 1000 ilə 2000 arasında heç bir sifariş yoxdur, ondan yuxarıda isə maksimum 138685-ə çatan dəyərlər var. Buna görə hədd 1000 seçildi (97 sətir). Bu dəyərlər saxlanıldıqda ən yüksək gəlirli ay 2026-02 görünürdü, silindikdən sonra 2026-03 oldu.

Məhdudiyyət: hədd data paylanmasına əsaslanan qərardır, 500-1000 aralığındakı sətirlər ayrıca təsdiqlənməyib.

## 7. pandas və Polars
Nəticələr eynidir: 48 qrup, maksimum fərq 1.09e-11.

Ölçülən əməliyyat: oxuma, təmizləmə, birləşdirmə, şəhər × ay gəliri (3 ölçmə).

| Kitabxana | Ölçmələr (san) | Orta (san) |
|---|---|---|
| pandas | 0.3588, 0.3781, 0.3631 | 0.3667 |
| Polars | 0.0356, 0.0345, 0.0367 | 0.0356 |

Bu ölçmədə Polars təxminən 10.3 dəfə sürətlidir. Qeyd: pandas funksiyası əlavə olaraq log üçün dəyişən sətirləri sayır, ona görə müqayisə tam eyni yük deyil.

explain() çıxışı göstərir ki, Polars filtrləri join-dan əvvələ çəkir və müştəri faylından 4 sütundan yalnız 2-sini oxuyur.

## 8. İstifadə olunan alətlər
- df.sample(15, random_state=1): faylın ortasındakı sətirlərdə completed və Completed fərqini görmək olur.
- df.describe(include="all"): mənfi və həddən böyük məbləğləri bir baxışda göstərir.

## 9. Polars explain() çıxışı
Tam plan main.py işə salındıqda "POLARS OPTIMIZED QUERY PLAN" bölməsində çap olunur.

```text
POLARS OPTIMIZED QUERY PLAN
SORT BY [col("city"), col("month")]
  AGGREGATE[maintain_order: false]
    [col("amount").sum().alias("revenue")] BY [col("city"), col("month")]
    FROM
    simple π 3/3 ["city", "month", "amount"]
       WITH_COLUMNS:
       [col("order_date").dt.to_string().alias("month")] 
        simple π 3/3 ["order_date", "amount", "city"]
          INNER JOIN:
          LEFT PLAN ON: [col("customer_id")]
            simple π 3/3 ["order_date", "amount", ... 1 other column]
              FILTER (((col("amount") > 0.0) & (col("amount") <= 1000.0)) & (col("order_date") <= 2026-12-31)) & (col("status") == "completed")
              FROM
                simple π 4/4 ["order_date", "amount", ... 2 other columns]
                   WITH_COLUMNS:
                   [col("status").str.strip_chars([null]).str.to_lowercase(), col("amount").cast(Float64), col("order_date").str.strptime(["raise"])] 
                    simple π 4/4 ["customer_id", "order_date", ... 2 other columns]
                      UNIQUE[maintain_order: false, keep_strategy: First] BY Some(["order_id"])
                        simple π 5/5 ["customer_id", "order_date", ... 3 other columns]
                          Csv SCAN [orders_2026201210.csv]
                          PROJECT 5/5 COLUMNS
                          ESTIMATED ROWS: 64624
          RIGHT PLAN ON: [col("customer_id")]
            UNIQUE[maintain_order: false, keep_strategy: First] BY Some(["customer_id"])
              simple π 2/2 ["city", "customer_id"]
                 WITH_COLUMNS:
                 [col("city").str.strip_chars([null]).str.to_uppercase().replace([["BAKU", "GENCE", … "LANKARAN"], ["BAKI", "GƏNCƏ", … "LƏNKƏRAN"]])] 
                  NDJson SCAN [customers_2026201210.jsonl]
                  PROJECT 2/4 COLUMNS
          END INNER JOIN

```
