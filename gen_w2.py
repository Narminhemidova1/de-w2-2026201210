# gen_w2.py — Həftə 2 fərdi “çirkli” dataset generatoru
import csv, random, sys, json
sid = int(sys.argv[1]); rnd = random.Random(sid)
n_cust, n_ord = 2000 + sid % 500, 60_000 + sid % 20_000
cities = {"Bakı": ["Bakı", "BAKU", "baki", " Bakı "], "Gəncə": ["Gəncə", "Gence", "GANJA"],
          "Sumqayıt": ["Sumqayıt", "Sumgait"], "Lənkəran": ["Lənkəran", "Lankaran"]}
with open(f"customers_{sid}.jsonl", "w", encoding="utf-8") as f:
    for c in range(1, n_cust + 1):
        city = rnd.choice(list(cities))
        rec = {"customer_id": c, "city": rnd.choice(cities[city]),
               "email": None if rnd.random() < 0.04 else f"user{c}@mail.az",
               "phone": rnd.choice(["+994 50 ", "050-", "(055) "]) + str(rnd.randint(1000000, 9999999))}
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if rnd.random() < 0.01:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
with open(f"orders_{sid}.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["order_id", "customer_id", "order_date", "status", "amount"])
    for o in range(1, n_ord + 1):
        amt = round(rnd.lognormvariate(3.5, 0.8), 2)
        r = rnd.random()
        if r < 0.005: amt = -amt
        elif r < 0.008: amt = "N/A"
        elif r < 0.010: amt = round(amt * 500, 2)
        d = f"{rnd.randint(1,28):02d}.{rnd.randint(1,12):02d}.2026"
        if rnd.random() < 0.002: d = "15.03.2027"
        row = [o, rnd.randint(1, n_cust + 30), d,
               rnd.choice(["completed", "Completed", "cancelled", "new"]), amt]
        w.writerow(row)
        if rnd.random() < 0.006: w.writerow(row)
print(f"customers_{sid}.jsonl və orders_{sid}.csv yaradıldı")