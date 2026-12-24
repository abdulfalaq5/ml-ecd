# TODO — Sistem ECD ML (implementasi Proposal PHR Bab 1–12)

> **Acuan utama:** *Technical Proposal PHR — ML-Based Real-Time ECD Prediction, Bab 1–12* (20 Nov 2026). Penanda [PHR x.y] = bagian proposal.
> Struktur TODO mengikuti **roadmap Fase 0–5 bergerbang** [PHR Bab 10] dan **fase kapabilitas K1–K5** [PHR 4.6A].
> Semua komponen berjalan di **Docker** (`docker compose up`).
> **Update 21 Nov 2026 (v3.0):** seluruh dokumen diselaraskan dengan proposal PHR. Rincian perubahannya ada di desain, tabel "Penyesuaian v3.0".

---

## 0. Status & Prioritas Sekarang

### Daftar kerja per 12 Des 2026 (pertanyaan klien a–p + paket "Sumur being drilling")

**Sudah selesai & terpasang:**
- [x] TD casing tahan lonjakan depth (GW339 9.909 → 5.652 ft): `routers/casing.py` `td_from`
- [x] Track ke-4 Persiapan Running Casing berjudul "Indikasi" + keterangan bila kosong (dicek di browser: BEKA-254, GW339)
- [x] Rec 03/04 dengan DEPTH berisi TVD dipetakan ke MD lewat survey: `core/depth_ref.py`; data lama KIRA 003 (MW + PPFG), MINAS-2212 & BEKA-254 (PPFG) ikut dikoreksi
- [x] Rec 07 STYP "Short Collar" tidak lagi menggeser inklinasi/azimuth
- [x] Muat AMPUH 0036, AMPUH 035, KOPAR 51, KB 579, MINAS 2203 (peran train, model belum dilatih ulang)
- Backup sebelum perubahan: `backups/20261212_050419`; image rollback: tag `sebelum-20261212` (backend & frontend)

**Daftar lanjutan** (tanda [x] = selesai & terpasang di live 12 Des 06:20; backup `backups/20261212_061527`, image rollback tag `sebelum-20261212b`):
1. [x] **Filter kedalaman ECD** (`core/features.py` `hole_reached_robust`) macet sesudah jeda data / koreksi depth. **Aktif (default `drilled_ft=50`), terpasang di live 14 Des 20:41; backup `backups/20261214_203609`, image rollback tag `sebelum-20261214b`.** Uji baca-saja di 32 sumur: hanya MW KOTABATAK 00583 yang berubah (hole 141 → 5.700 ft sejak 11 Des 05:58 WIB, MW 8,6 → 9,3 ppg, 2.435 label ECD, MAE v10 0,507 → 0,118). RECO 002: hole depth berubah di 2.976 baris, MW / MAE tetap. 30 sumur lain tidak berubah (MINA-2223 tidak lagi berbeda sesudah upload ulang)
2. [x] MW default halaman casing selalu isian waktu terakhir walau MW per kedalaman sudah lebih baru (`routers/casing.py` `defaults`)
3. [x] (p) Dari ECD Forecast ke Data & Upload langsung membuka sumur yang sama, dengan tombol "← Rig & Sumur"
4. [x] (o) Tally otomatis terhubung ke Section & lubang; cek tally BEKA 00257 (DP 5" ID 2,25", berat sampai 145 lb/ft) → berat di file ternyata kumulatif klb; parser diperbaiki. Tally BEKA 00257 yang **tersimpan** belum dikoreksi (menunggu persetujuan)
5. [x] (d, e) Report ECD Forecast: rencana, grafik, margin, regresi R² + scatter, ekspor
6. [x] (l) Label trip: DP/BHA, Casing/Liner, Clean-out, Lainnya: otomatis (perkiraan) + bisa dipilih manual
7. [ ] (m) Record 08 (GR, resistivity, porosity); file contoh hampir kosong (KB 579 tanpa nilai GR, MINAS 2203 puluhan–ratusan titik): menunggu LAS LWD / export ulang dari klien
8. [x] (b) Upload DDR PDF → draft event untuk direview: `ingest/ddr.py`, tombol di Riwayat Event; 20 DDR contoh → 18 usulan
9. [ ] (f) Insight casing tambahan: hasil wiper trip & drag PU/SO, batas kecepatan RIH (surge), titik break circulation, centralizer, riwayat loss. Belum dimulai: metode hitung surge & centralizer perlu disepakati dulu
10. [x] Steering Sheet terbaca keliru sebagai Rec 01; Drilling Parameter (Excel) gagal dibaca → keduanya tabel slide–rotate, kini dilewati dengan keterangan
11. [ ] (a) MW per waktu tidak lepas bila MW di titik depth berikutnya sama dengan sebelumnya. Mengubah prediksi; "lepas di titik Rec 04 berikutnya" merusak GW339 (titik tiap 0,5 ft bernilai sama) → perlu kriteria lain + persetujuan

12. [x] **Kesiapan training per sumur** (menu ML Model; `ml/readiness.py`) + pilihan "Hanya latih sumur yang datanya lengkap". Terpasang di live 12 Des 07:28 (backup `backups/20261212_072220`, image rollback tag `sebelum-20261212c`). Dari 17 sumur train: 8 siap, 8 kurang lengkap, 1 tidak bisa dipakai (KOPAR 51). Pilihan itu default mati: uji RF, MAE rata-rata 7 sumur uji = 0,279 (7 sumur siap, tanpa BEKA-253), 0,288 (11 sumur v10), 0,266 (semua 16 sumur)
13. [x] **Tampilan baru ECD Forecast + laporan**: mud weight window per kedalaman, angka awal → akhir, P10–P90 empiris, teks siap kirim WhatsApp, panel grafik gaya Live Monitor (gelap/terang, track bertumpuk, semua skala di kiri, strip kedalaman; `components/forecastLive.tsx`; laporan tetap grafik lama), sheet Excel "Hidraulika & window". Terpasang di live 12 Des 07:28. Perilaku berubah: bit di dalam casing → batas formasi di kedalaman bit tidak dipakai, margin bawah = MW statis terhadap open hole. SPP hanya aktual terakhir; P10–P90 cakupan ±78% (terendah KB 579 49%)
14. [x] **Klien 12–13 Des: ECD Forecast & MW** (terpasang di live 13 Des 06:10; kedalaman isian MW BEKA 00257 & SIKL 038 diperbarui, LAS LWD BEKA 00257 di-upload): ECD ⓥ + ECD aktual (PWD) berdampingan sebelum jam mulai, ECD aktual di grafik mud weight window, batas bawah PP/SFG ungu (kuning dikira ECD ⓥ), nama garis di grafik, BHCP dijelaskan; tabel kelengkapan menampilkan isian MW per waktu + hole depth, `hole_md` dihitung ulang saat data Rec 01 masuk (`refresh_mw_hole`); track resistivity di Persiapan Running Casing
15. [ ] **MFT (tekanan formasi terukur)**: usulan upload Excel MFT Weatherford → titik PP terukur di track ppg + ΔP differential sticking. Contoh SIKL 038 (11 Des): PP terukur ±4,4–6,3 ppg; cocok dengan PPFG di sebagian sand (selisih ≤0,2), tapi 4.032 ft terukur 4,65 vs PPFG 2,68. Kolom TVD di file = MD, jadi EMW harus dihitung ulang dengan TVD survey. Hidrostatik alat ≈10,3 ppg vs MW 9,8: klien 13 Des: mud report 9,8 → MW tetap 9,8, selisih ±0,5 ppg belum terjelaskan
16. [ ] MUTI00011 (GW 336): LAS PEX-HALS (GR, HCAL, HLLD; bit 8,5", casing 9-5/8", TD driller 3.610 ft) terbaca parser; sumur belum dibuat di sistem
17. [x] **Klien 13 Des: Trip Performance & log ASCII** (terpasang di live 13 Des; backup `backups/20261213_071347`, image rollback tag `sebelum-20261213b`): panel gelap/terang gaya Live Monitor, judul "Estimated stand/joint per hour", satu garis per trip, titik per stand disembunyikan (kotak centang untuk menampilkan), T&D dan kecepatan turun = median 5 stand; upload log di Persiapan Running Casing menerima LAS / ASC / TXT / CSV / XLSX / ZIP tanpa template, kurva dikenali dari nama lalu keterangannya
18. [x] **Kolom Kualitas di Kesiapan training** (klien 13 Des: "kualitas data bagaimana"; `label_quality` di `ml/readiness.py`): ECD − MW median (P5…P95), lonjakan > 3 ppg, selang kedalaman dengan median > 1,5 ppg. Hanya penanda, tidak mengubah status maupun sumur training. Terpasang di live 13 Des 08:34 (backup `backups/20261213_082913`, image rollback tag `sebelum-20261213c`). Perlu dicek: KB 581, BEKA-253, BEKA-254, BEKA-255, BLSE-055, MINAS 2218. Uji membuang titik lonjakan dari training (maks ±3.000 titik per sumur): MAE LOWO RF 0,220 → 0,216, tetapi blind 0,323 → 0,335 (LGBM 0,326 → 0,331) → titik lonjakan TIDAK dibuang
19. [x] **MW per waktu tanpa Rec 04** (`apply_mw_changes` di `core/data.py`): MW kosong di jendela pendek (monitor, forecast) bila isian terakhir sebelum awal jendela dan tabel Rec 04 kosong. Kena KB 581 dan KOPAR 51; jalan sementara = satu baris MW per kedalaman di 0 ft. Terpasang di live 13 Des 08:44 (backup `backups/20261213_084023`, image rollback tag `sebelum-20261213d`). Halaman Profil Depth masih hanya memakai MW per kedalaman
20. [x] **Batas Type S 15° → 12° dan ringkasan ΔECD per rentang** (klien 13 Des: GULA0010 = S, AMPUH 035 = J; "ΔECD dari start–stop time?"): `core/welltype.py` (hanya GULA0010 berubah label, J → S; pengelompokan saja); kotak ΔECD Live Monitor menyebut jam (stop time) + median & maks ECD terukur − MW di rentang itu beserta jamnya (`delta_ecd_range` di `core/analysis.py`; pompa hidup, lonjakan > 3 ppg hanya dihitung jumlahnya). Terpasang di live 13 Des 09:19 (backup `backups/20261213_091455`, image rollback tag `sebelum-20261213e`)
21. [x] **Label sumber MW di Live Monitor** (dulu selalu "MW: Rec 04"): isian per waktu + jam mulai, isian per kedalaman, atau Rec 04 (`mw_source` di `routers/monitor.py`, penanda `mw_timed` di `core/features.py`). Hanya label, angka tidak berubah. Terpasang di live 13 Des 09:30 (backup `backups/20261213_092537`, image rollback tag `sebelum-20261213f`)
22. [x] **PPFG dari Excel + batas PP** (klien 13 Des, LIBO SE 91; terpasang di live 13 Des 18:44; backup `backups/20261213_183823`, image rollback tag `sebelum-20261213g`): batas bawah input manual PP / SFG 4 → 0 ppg (`core/ppfg_input.py` `LIMITS`); template PPFG manual dan Stress Profile Geomechanics (TVD, PP, FG, SFG, SHMAX, OBG) bisa di-upload di Data & Upload (`ingest/ppfg_excel.py`), dulu diterima diam-diam sebagai Rec 01 kosong. TVD → MD lewat survey, tersimpan draft, pesan salah menyebut baris Excel
23. [x] **Preset "PHR WK Rokan" di Live Monitor** (Standarisasi Template Log PHR; terpasang di live 13 Des 18:44, bersama no. 22): `components/PhrLog.tsx`, 5 track, 1 inci = 10 menit, skala tetap. Belum ada: gamma ray, collar RPM, stick slip, impeller RPM, BHT (perlu kolom baru + baca ulang file mentah), tombol PNG, dan versi ECD Forecast. Menunggu klien: sumber Remark, garis FG
24. [x] **RPM & torque salah di 8 sumur** (ditemukan 13 Des, cek file mentah; perlu sebelum training ulang): KIRA 003 (RPM asli di SURFRPM), KB 579 (kolom RPM & TORQUE kedua), BEKA-253 / MINAS 2203 / LIBO SE 91 (semua kanal RPM & torque 0 di file → export ulang, atau dianggap kosong), AMPUH 0036 / AMPUH 035 / KOPAR 51 (torque ft·lb terbaca kft·lb, 1.000×; juga BEKA 00257 1–2 Des). Kesiapan training belum mendeteksi ini (hanya cek kosong). **Terpasang di live 13 Des 19:55 dan data lama sudah diperbaiki (10 sumur, cadangan `20261213_194835`):** `ingest/rotary.py` (pilih kanal yang hidup, kanal mati → kosong sehingga Rec 02 / status "Sebagian" yang dipakai, satuan torque per jam dari besar nilai), `ingest/refix.py` + `python -m app.cli fix-rotary [--well] [--apply]` (data lama: hanya rpm & torque, aman diulang). Uji di salinan database: LOWO LightGBM 26 sumur 0,267 → 0,260 ppg, 5 sumur uji 0,446 → 0,450 (praktis sama); RF (algoritma v10) 0,262 → 0,258, sumur uji 0,436 → 0,439. Menunggu klien: torque KIRA 003, BEKA-253, MINAS 2203. Tidak diperiksa (arsip mentah tidak ada di folder sumur): BLSE 0056, MANGGA 0004, MINA 26 0017HZ, MINA 02222Hz, MINAS 2218, GULA0010, BEKA026
25. [x] **Label ECD macet di nilai tinggi** (usulan 13 Des): MUTI 011 23–24 Sep, ECD tertahan 17,87 / 19,95 / 18,47 / 19,17 ppg (19,95 selama ±90 mnt) padahal SPP ±400 psi tetap, lalu kembali ke ±10,6. Hanya titik itu yang dikeluarkan dari label, data aslinya tetap. Titik ECD − MW > 3 ppg juga ada di sumur lain (terbanyak BEKA-255 89, GULA0010 84, LIBO SE 91 32; perlu dicek dulu). MINAS 2218 TIDAK perlu dikeluarkan: ECD naik mulus 9,6 → 10,9 sepanjang lateral 8,5" (MW 8,6–8,8). **Terpasang di live 14 Des 20:23 (backup `backups/20261214_201742`, image rollback tag `sebelum-20261214a`):** `misread_ecd()` di `ml/pipeline.py`: ECD > 1,5 ppg di atas median 12 jam, setara > 50 psi, dan SPP naik < separuhnya. Hanya sumur training + catatan di Kesiapan training; blind, tampilan, dan kalibrasi live tetap memakai semua titik. Kena 484 titik di 19 dari 26 sumur training (MUTI 011 237, GULA0010 76, BEKA-255 36, LIBO SE 91 32). Uji RF (sampel ±3.000 titik per sumur): LOWO 0,258 → 0,256 (praktis sama); blind BLSO-717 0,630 → 0,224, BEKA026 0,278 → 0,276, KB 581 0,457 → 0,454; angka KOTABATAK 00583 dari uji ini tidak berlaku (MW-nya salah, lihat no. 1). Belum: PWD macet masih ikut menarik kalibrasi ECD ⓥ di Live Monitor
26. [x] **Ringkasan event DDR** (klien 14 Des; terpasang di live 14 Des 20:41; backup `backups/20261214_203609`, image rollback tag `sebelum-20261214b`): `summarize()` di `ingest/ddr.py`, satu event per jenis masalah per aktivitas, ringkasan di kolom `detail` (tampil di tabel Riwayat Event dan Remark log PHR), kalimat asli di `evidence`. Berlaku untuk DDR yang diupload sesudah terpasang
27. [x] **Latar gradasi** (klien 14 Des; terpasang di live bersama no. 26): Live Monitor (track ppg memakai zona PP/SFG · aman · FG), log PHR (skala & urutan track tetap), Trip Performance gelap & terang
28. [ ] **Margin & alert konsisten** (usulan dari Technical Review klien 14 Des, **menunggu keputusan klien / Geomekanik**): saat sirkulasi margin bawah hanya dihitung di bit, saat pompa mati memakai seluruh open hole. Usulan: PP (kick) = CRITICAL dan SFG (collapse) = WARNING dipisah, sirkulasi & statik dicek di kedalaman yang sama, tampilkan kedalaman + formasi titik batas, shoe sama di Live Monitor & Ramalan
29. [ ] **Tren ECD aktual & ECD ⓥ terhadap kedalaman** (permintaan klien 14 Des, **klien setuju 15 Des**, belum dikerjakan; tambah nama formasi dari PPFG): dari shoe sampai bit, disambung ramalan, di grafik mud weight window
30. [x] **Casing Alert Map, masukan klien 15 Des** (terpasang di live 16 Des 05:07; backup `backups/20261216_045110`, image rollback tag `sebelum-20261216a`): skala ROP tetap 0–600 ft/jam, track inklinasi (skala min–max aktual), garis DLS halus (rata-rata berbobot course 200 ft) + tortuosity kumulatif & TI open hole, alert prioritas (`prioritize()` di `core/casing_map.py`: terberat per jenis dulu lalu skor; default 8 tampil di peta & PowerPoint, sisanya di tab Semua). KOTABATAK: 24 → 8 (pack-off ×3, DLS, collapse T_TET1, loss, differential sticking, wiper). Download PowerPoint diuji jalan (peta baru & tersimpan)
31. [ ] **Training V12** (klien setuju 15 Des, MUTI 011 tetap ikut, titik ECD salah baca dikeluarkan): dijalankan 16 Des 04:46 WIB dari server (login admin `.env` ditolak), sumur & algoritma sama dengan V11. Selesai 05:07, id 17, **candidate** (V10 tetap aktif). LOWO 0,233 (V11 0,253, V10 0,258). Blind BEKA026 / BLSO-717 / KB 581: V10 0,240 / 0,239 / 0,488; V11 0,263 / 0,543 / 0,465; V12 0,255 / 0,247 / 0,474. Shadow BEKA 00257 / KOTABATAK 00583 / PDSI 53.2: V10 0,371 / 0,169 / 0,377; V12 0,333 / 0,129 / 0,474. Belum dipromosikan: menunggu keputusan
32. [ ] Usulan, **belum disetujui**: peringatan Section ≠ wellbore geometry (KOTABATAK tersimpan 17,5"/12,25", geometry 12,25"/8,5"); Directional Proposal SLB terbaca sebagai survey (sekarang 0 baris); kolom MARKER Stress Profile → formasi; acuan Ramalan dari titik drilling saja; import WPP sebagai target Trip Performance
33. [x] **Wellbore Quality & Casing Readiness, masukan klien 17 Des** (terpasang di live 17 Des 06:34; backup `backups/20261217_062912`, image rollback tag `sebelum-20261217a`): judul "Post-Drilling Wellbore Quality & Casing Readiness Assessment" (halaman, menu, PowerPoint); upload wellplan SLB Proposal Geodetic Report (`core/wellplan.py`, kolom baru `wells.well_plan`, terpisah dari survey; Data & Upload menolak wellplan) → DLS / inklinasi / tortuosity plan vs aktual + top formasi dari kolom Comments; drilling hours (on-bottom, shoe → TD, open hole s.d. data terakhir, ROP rata-rata); alert, bukti, rekomendasi & saran dalam bahasa Inggris bila bahasa EN (`lang`); saringan pack-off di peta saja (flow < 0,8× normal, atau saat bor SPP naik < 30 %; berulang di kedalaman sama ≥ 30 mnt tetap dipakai) — KOTABATAK 78 → 15 pack-off, alert lubang 4.422–4.446 & 4.609–4.631 ft. Detektor Anomaly / Live Monitor tidak berubah. Menyusul: ringkasan trip setelah TD (no. 2), WPP sebagai target (no. 8), template PHR Forecast / Anomaly (no. 11), batalkan draft / tarik PPFG (no. 12)
34. [x] **Ambang pack-off psi & torque kft·lb** (klien 17 Des; terpasang di live 17 Des 06:46; backup `backups/20261217_064045`, image rollback tag `sebelum-20261217b`): ambang absolut di Pengaturan (`spp_rise_psi` 350, `torque_rise_kftlb` 3; 0 = tidak dipakai) — pack-off SPP naik ≥ 350 psi dari normal, torque spike ≥ 3 kft·lb di atas torque normal saat drilling (syarat tambahan detektor, berlaku juga di Anomaly / Live Monitor). KOTABATAK 8,5": pack-off 78 → 0 (≥ 350 psi hanya 1 sampel 30 dtk, durasi minimum 1 mnt; wash/ream berulang 4.435 ft maks 280–330 psi), torque spike 4 → 0 (kenaikan 1,4–2,4 kft·lb); alert 4.422–4.446 ft hilang. Sumur lain 7 hari: BEKA 00257 1 pack-off, PDSI 53.2 1, BEKA 0259 0
35. [x] **Klien 17 Des: pack-off ≥ 300 psi, saringan saat bor dimatikan** (terpasang di live 17 Des 07:04; backup `backups/20261217_065847`, image rollback tag `sebelum-20261217c`): Pengaturan live `spp_rise_psi` 350 → 300 (17 Des 06:57, audit "detectors_update"; catatan: simpan Pengaturan membekukan semua nilai detektor saat itu); Casing Map `po_onbottom_pct` default 0 (mati). KOTABATAK: 1 pack-off 4.504 ft (ADVISORY, saat bor), tidak ada alert masalah lubang
36. [x] **Klien 17 Des: rentang waktu, trip setelah TD, overpull, logo** — live 17 Des 08:27 (backup `20261217_071553`, tag `sebelum-20261217d`): kartu "Rentang waktu data" (otomatis bor = shoe → TD, setelah TD = TD → section berikutnya / data terakhir; start / stop time manual WIB); trip setelah TD dibagi per run dari permukaan (`cm.split_runs`), jenis ditebak dari jarak sambungan (casing ±34–48 ft, DP stand ±61 ft) dan bisa diubah: wiper / RIH casing (alert baru "Set-down saat RIH casing") / tidak dipakai. KOTABATAK run 2 (15 Des 21:44 → 16 Des 06:00) = 61 ft → trip BHA/DP, bukan casing. Overpull: baseline pick-up dipisah berputar / tanpa putaran (back-ream 108–111 vs tarik 120–131 klb) — KOTABATAK 26 → 0 overpull, BEKA 00257 15 → 1; overpull tanpa baseline mode sama (< 30 mnt data mode itu) tidak dinilai. Logo PNG/JPG ≤ 500 KB di Pengaturan (`/api/branding/logo`, tersimpan di settings), tampil di judul & PowerPoint
37. [x] **Klien 17 Des: warna plot Casing Map** — live 18 Des 05:09 (backup `20261218_050236`, tag `sebelum-20261218a`): plan inklinasi & DLS hijau putus-putus tebal (#00A651); DLS plan = garis halus 200 ft (`plan.dls_smooth`) dibanding DLS aktual halus; tortuosity aktual ungu tua tebal vs plan merah muda putus-putus. Belum disetujui: skala PPFG min/max, top formasi manual (wellplan & PPFG hanya punya top dari 4.698 ft), deteksi bit depth macet (KOTABATAK 16 Des 22:30 → 17 Des 04:00 bit 1.749 ft beku)
38. [x] **Klien 17 Des: forecast & trip dangkal BEKA 0259** — live 18 Des 05:09 (backup `20261218_050236`, tag `sebelum-20261218a`): (a) bor dengan target + jam: setelah target tercapai label "circ" (bukan Drill); ringkasan `td` (jam tiba TD) + KPI "TD rencana tercapai" terpisah dari akhir rencana. (b) margin statis: tanpa open hole (shoe kosong) batas bawah diinterpolasi di kedalaman lubang, bukan baris PPFG terdekat (BEKA 0259 −0,88 → −0,85 = hitungan klien); kedalaman batas bawah yang menentukan (`lower_oh_md`) tampil di kartu. (c) plot kedalaman: ECD aktual digambar di kedalaman sensor (bit − offset); offset = isian section → tally BHA (BEKA 0259 BIT 22" BHA#1 94,1 ft) → default 40 ft; data asli sesudah jam mulai ikut tampil (magenta) setelah "Buka data asli". Klien menyebut 109 ft: tunggu konfirmasi, isi di Section. (d) Trip: stand POOH < 100 ft dari dasar tetap dihitung (gerak naik bukan sambungan bor); trip seluruhnya di atas 1.500 ft cukup 3 stand. BEKA 0259 POOH 18 Des 474 → 146 ft (6 stand) kini terbaca (sebelumnya 0); KOTABATAK tiap POOH +1 stand pertama, jumlah trip sama. Catatan: forecast 22" BEKA 0259 meleset rendah 0,28 ppg (aktual 9,9–10,6 vs 10,09 → 9,58), perlu kajian tersendiri
39. [x] **Klien 18 Des: wellplan Sperry + teks DLS** — live 18 Des 05:31 (backup `20261218_052451`, tag `sebelum-20261218b`): tab wellplan dipilih dengan skor (nama tab plan/proposal/rev +3, distance/actual/parameter −5, judul plan +3, mulai ±0 ft +2, marker ≥ 2, jumlah titik) — SIKL26_01 .xlsm Drilling Parameter: dulu terbaca tab "Distance to Plan" (survey aktual 27 titik), kini tab "… Rev A0" (190 titik s.d. 4.783 ft, casing 9-5/8" 847, T_PTA … T_MN4200). Komentar program survey ("3_MWD+HRGM+AX+Sag") dibuang, juga bila digabung dengan casing; "T_xxx - Target" = formasi; "EOD" = titik. KOTABATAK tetap sama (24 marker). Pesan upload menyebut tab yang dibaca. Bukti DLS: "inc 4°" terbaca klien sebagai DLS 4 (BEKA 0259 264 ft: DLS 3,01, Incl 3,82) → kini "inklinasi di titik itu 3.8°"
40. [x] **Klien 18 Des: forecast section dangkal turun di bawah 10 ppg** — live 18 Des 05:31 (backup `20261218_052451`, tag `sebelum-20261218b`): penyebab = geometri hidraulika dari tally: komponen ber-blade (sleeve motor 21-7/8" 33 ft, stabilizer 20") dihitung silinder penuh → celah 0,06" → APL 99 ppg, c = 0,014, bentuk ECD vs kedalaman mengikuti BHA → turun ±0,6 ppg / 200 ft. Kini bit/stab/sleeve/reamer (atau OD ≥ 85% OD bit) memakai OD badan komponen polos di atasnya: 22" APL 0,017 ppg (0,3 psi). Uji mundur 70 potongan / 12 sumur section < 2.000 ft (6 jam, rencana = aktual): hanya BEKA 0259 & SIKL 038 berubah; BEKA 0259 MAE 0,198 → 0,164, SIKL 038 0,392 → 0,374, sumur lain sama. Kasus klien (mulai 17:00, rencana 550 gpm, MW 8,7): ramalan 10,20 → 9,59 kini 10,16 → 10,02, MAE 0,346 → 0,175, bias −0,27 → −0,03. Varian "split" (sisa ECD−MW sebagai densitas tetap) diuji, tidak lebih baik → tidak dipakai. Catatan: secara rata-rata ramalan dangkal setara "ECD tetap" (0,192 vs 0,202 ppg); AMPUH 037 & SIKL 038 meleset rendah ±0,33–0,37 ppg (tanpa PV/YP / dasar lain) — belum dikaji
41. [x] **Klien 18 Des: offset PWD dari tally = perkiraan** — live 18 Des 05:49 (backup `20261218_054328`, tag `sebelum-20261218c`): klien bertanya "94 ft dari tally ada di mana": tally BHA#1 tidak memuat posisi sensor, sistem memakai titik tengah komponen "MWD_8\" XEM + APWD" (75,98 + 36,23/2 = 94,1 ft); klien menyebut 109 ft (masih di dalam collar MWD 75,98–112,21 ft). Keterangan "titik tengah MWD, perkiraan; isi jarak bit → sensor dari data tool MWD" di halaman ECD Forecast dan di tabel Section ("dari tally: … ft (tengah MWD, perkiraan)"). Hanya teks, perhitungan tidak berubah
42. [x] **Klien 18 Des: unduh PDF Casing Alert** — live 18 Des 06:20 (backup `20261218_061400`, tag `sebelum-20261218d`): ekspor PNG dari PowerPoint pecah (Windows 96 dpi ±1.280 px + kompresi WhatsApp). Tombol "⬇ Download PDF" di samping PowerPoint: tata letak sama (halaman 1 peta + catatan + ringkasan, halaman 2+ tabel alert berlanjut otomatis), teks & tabel vektor (Helvetica), grafik gambar 3×, logo. Dibuat di browser (`components/casingPdf.ts`, jspdf 2.5.2 + jspdf-autotable 3.8.4, dimuat saat diklik). Simbol di luar WinAnsi diganti ASCII (→ "->", ▲/△ → [W]/[A], ⓥ → (v)). Uji mock KOTABATAK: 2 halaman, 772 KB
43. [x] **Klien 18 Des: trip casing dangkal & resistivity LAS** — live 19 Des 05:00 (backup `20261219_045428`, tag `sebelum-20261219a`): (a) mode String otomatis pindah ke single joint mulai 3 joint bila seluruh tarikan di atas 1.500 ft (dulu 5); BDSI 61 casing 18-5/8" rentang 09:00–11:22 kini 4 joint 75→208 ft (dulu "tidak ada stand"). (b) garis rata-rata 5 stand mulai dari stand pertama (min 1, dulu 3): POOH 22" BDSI 61 mulai 418 ft (dulu 306). KOTABATAK & BEKA 00257: jumlah trip sama. (c) parser log Casing Readiness mengenali mnemonic bersufiks (P40H_ECO): LAS EcoScope BEKA 00257 8,5" kini resistivity P40H (dulu A16H dangkal). File itu tanpa caliper terukur (AREA = ukuran bit); berisi ECD_ECO memori. Belum di-upload ke live
44. [x] **Klien 19 Des: hapus / reset PPFG & syarat 3 stand** — live 19 Des 06:10 (backup `20261219_060355`, tag `sebelum-20261219b`): (a) Formasi & FG: tombol **Hapus** untuk versi draft (baris ikut dihapus, admin), **Batalkan approve** untuk versi approved → status `withdrawn` (data tetap untuk audit), versi yang terakhir di-approve sebelumnya (superseded) aktif lagi; tanpa versi sebelumnya sumur tanpa PPFG approved. Audit `ppfg_delete` / `ppfg_withdraw`; alert yang sudah tercatat tidak dihitung ulang. (b) Trip: `trip_min_stands` 5 → 3 untuk semua kedalaman (KOTABATAK 7, BEKA 00257 8, BEKA 0259 1 trip: sama); garis tetap rata-rata 5 stand (3 stand 1,5–3× lebih bergerigi). Cache acuan rig `trip_bench` VERSION 2 (dihitung ulang)
45. [x] **Klien 19 Des: model surge / swab di Casing Readiness** — live 19 Des 06:29 (backup `20261219_062257`, tag `sebelum-20261219c`): `core/surge.py` steady-state (Burkhardt, Kc 0,45, rugi gesek power-law `hydraulics.grad` sama dengan ECD Forecast). Per posisi ujung string tiap 25 ft: kecepatan maks RIH casing (EMW ≤ FG − 0,2; float tertutup, opsi auto-fill memakai ID casing tally / nominal) dan POOH string bor (EMW ≥ PP + 0,1; tally BHA → katalog). Reologi & ID casing atas dari Section (baris di TD), lubang = ukuran bit. Track "Kec. maks (ft/mnt)" + alert `surge` / `swab` (ADVISORY < 60, WARNING < 30 ft/mnt puncak) dengan detik per joint 40 ft / stand 62 ft (rata-rata = puncak / 1,5), ringkasan ikut PowerPoint / PDF. KOTABATAK 7" (PV 11 / YP 23): RIH maks 240 ft/mnt di shoe → 35 ft/mnt di TD 5.700 ft (ADVISORY 4.662–5.700); auto-fill 101 ft/mnt; POOH tidak membatasi (≥ 234). Casing run aktual 17–18 Des rata-rata 22–27 ft/mnt (1.500–2.500 ft), 4–14 ft/mnt (> 3.000 ft): selalu di bawah batas model. Waktu analisa +1 detik. Tidak dimodelkan: percepatan, gel strength, caliper
46. [x] **Klien 19 Des: Rec 08 (log realtime) di Casing Readiness** — live 19 Des 06:45 (backup `20261219_063945`, tag `sebelum-20261219d`): Upload log menerima LAS Navita Rec 08 berbasis waktu: GR (MG1C → GR → MG2C), resistivity (A40H → MR2 → A16H → MR1), caliper MCLP (mm → in); kedalaman = kolom sensor (DG1M / DR2M / DCLM) bila terisi, bila kosong bit depth − offset saat bit di dasar (isian "Offset sensor Rec 08", default 45 ft). Contoh BDSI 60 / BEKA 00257 8,5" (16–18 Des): hanya GR & MR2 terisi; GR realtime vs GR memory EcoScope paling cocok di bit − 45 ft (korelasi 0,60 vs 0,42 tanpa geser, selisih median 1 API) → 1.269 titik 3.140–4.565 ft. Offset yang sama dipakai untuk resistivity. Rec 08 di Data & Upload: pesan menunjuk ke Casing Readiness. File klien belum di-upload ke live
47. [x] **Klien 19 Des: analisa POOH setelah TD di Casing Readiness** — live 19 Des 07:07 (backup `20261219_065825`, tag `sebelum-20261219e`): run setelah TD berjenis wiper / POOH BHA → stand TOH dari Trip Performance (2 detik). (a) kecepatan per stand: puncak = rata-rata gerak × 1,5 dibanding batas swab model di kedalaman itu → alert `pooh_fast` (ADVISORY); titik "POOH aktual" di track Kec. maks. (b) hole fill per 5 stand: turunnya trip tank (isi ulang > 1 bbl/30 detik diabaikan, blok pump out dilewati) vs perpindahan baja DP (berat dari OD string ±7 % tool joint, 5" 19,5 ppf = 0,0076 bbl/ft): < 0,7× = WARNING, < 0,4× median trip itu = ADVISORY → alert `swab_fill`. Tanpa trip tank (BEKA 00257 / 0259): tidak dicek, disebut di ringkasan. (c) alert wiper diberi litologi dari GR log (shale ≥ 105, sand ≤ 75 API). KOTABATAK: 110 stand, 0 di atas batas swab (puncak 17–41 vs batas ±250 ft/mnt); 22 blok, hole fill median 2,6× baja; 1 ADVISORY 4.101–4.411 ft (14/12 23:35, 1,45× vs median 4,5×, di interval overpull 48 klb)
48. [x] **Klien 19 Des: judul Preliminary / Post POOH dan tight spot per run** — live 19 Des 07:37 (backup `20261219_073154`, tag `sebelum-20261219f`): (a) judul peta / PowerPoint / PDF otomatis "Preliminary Prior to POOH – …" selama rangkaian bor belum sampai permukaan (bit < 300 ft) setelah TD, lalu "Post POOH – …" (juga bila sudah ada run casing); `phase` di hasil analyze, `to_surface` per run. (b) alert tight spot (wiper) menyebut jumlah kejadian per run trip BHA yang melewati interval itu: bersih di run berikutnya → ADVISORY dan skor ×0,5; berulang (≥ 2 run termasuk run terakhir) → WARNING dan skor ×1,5; baru muncul di run terakhir → tetap. KOTABATAK: 6 tight spot baru di run 2 (trip BHA dari permukaan), 1 (5.657 ft) bersih di run 2; potong 15/12 06:00 → Preliminary
49. [x] **Klien 19 Des: arsir alert lebih mencolok** — live 19 Des 07:41 (frontend saja, tag `sebelum-20261219g`): arsir zona alert di track Casing Readiness (juga gambar PowerPoint / PDF) opacity WARNING 0,16 → 0,32, ADVISORY 0,08 → 0,20, plus garis tepi warna alert (WARNING solid 1,5 px, ADVISORY putus-putus 1 px)
50. [x] **Klien 19 Des: ambang overpull disamakan 10 klbf** — live 19 Des 08:00 (backend saja, backup `20261219_075427`, tag `sebelum-20261219h`): default Casing Readiness `wiper_klb` 15 → 10, `wiper_warn_klb` 25 → 20 (sama dengan detektor global: overpull 10 klbf, WARNING 2× = 20; setelan detektor live memang sudah 10, tidak diubah). Berlaku juga untuk alert set-down / overpull saat RIH casing. KOTABATAK: jumlah alert tetap 10, hanya zona 5.647–5.667 melebar jadi 5.641–5.694 ft; BEKA 0259 tetap 0
51. [x] **Klien 19 Des: dashboard ringkas** — live 19 Des 08:54 (frontend saja, tag `sebelum-20261219i`): menu Analisis Anomali dan Simulasi PWD Blackout disembunyikan (Laporan tetap: klien pakai untuk uji regresi ECD) dari sidebar (`HIDDEN_PAGES` di `components/ui.tsx`; halaman tetap ada lewat alamatnya, hapus path dari daftar untuk menampilkan lagi). Kartu Anomali / PWD Blackout di Dashboard Analytics dan tautan "Analisis Anomali →" di Live Monitor / Riwayat Event ikut disembunyikan. Log vs depth di Trip Performance tertutup default, tombol "Tampilkan Log vs depth" (tally drill string tetap bisa lewat tombol itu dan Data & Upload). Judul PENDUKUNG tidak tampil bila kosong (akun non-admin)
52. [x] **Klien 19 Des: Laporan Harian periode kosong & Cetak / PDF** — live 19 Des 12:25 (backup `20261219_121341`, tag `sebelum-20261219j`): (a) periode kosong = 1 jam terakhir data, tetapi tabel "Jam per state" memakai seluruh data sumur (BEKA 0259: KPI 60 mnt, tabel 64,7 jam). Sekarang tabel state, event, dan periode tersimpan memakai periode yang sama dengan hitungan (`build_summary`); arsip menampilkan jamnya, bukan "periode default". (b) Cetak / PDF hanya isi laporan: menu, form, arsip, tombol disembunyikan saat print; narasi dicetak sebagai teks penuh (bukan kotak bergulir)
53. [x] **Klien 19 Des: narasi laporan EN dan kategori akurasi uji ECD** — live 19 Des 12:25 (backup `20261219_121341`, tag `sebelum-20261219j`): (a) laporan menyimpan `lang` dari bahasa tampilan saat dibuat (Laporan, Ramalan ECD, PWD Blackout); narasi templat EN untuk harian/event, model, QC, rathole, blackout, uji ECD, forecast; prompt AI EN; judul laporan EN; "Buat ulang narasi" memakai bahasa tampilan saat ini; pilihan Jenis laporan diterjemahkan. (b) uji ECD: kategori Baik (MAE ≤ 0,2 dan ≥ 70 % dalam ±0,2) / Cukup (MAE ≤ 0,4 atau ≥ 40 %) / Perlu perhatian, tanda bias > 0,2 ppg; chip warna di atas grafik, kolom Akurasi di semua tabel, kalimat Akurasi di narasi (`accuracy_grade`). Laporan BEKA 0259 #22: model murni Perlu perhatian (bias −0,59, prediksi rendah), live Baik
54. [x] **Klien 19 Des: litologi di alert set-down / overpull saat RIH casing** (live 19 Des 13:45 WIB): alert `casing_rih` memakai `_litho` (GR median interval: shale ≥ 105, sand ≤ 75 API) seperti alert tight spot. KOTABATAK dengan LWD SLB ARC Run 2 (log #3, di-upload klien 19 Des 13:10): 1.749–1.904 shale, 4.528–4.548 dan 4.654–4.780 sand
55. [x] **Klien 19 Des: track Casing Readiness bertumpuk** (live 19 Des 13:45 WIB): dengan GR + resistivity + surge/swab (8 track) legend 3 baris menimpa track pertama dan nama sumbu bertumpuk. Tinggi plot sekarang ikut jumlah track (±78 px per satuan tinggi, minimal 560; skema sumur ikut), ruang legend dari perkiraan lebar teks, nama sumbu nameGap 40, "ROP (ft/jam)" diterjemahkan. Arsir zona yang bertumpuk: opacity dibagi akar jumlah zona yang menumpuk (garis tepi tetap), supaya kurva di 4.100–5.700 ft KOTABATAK tetap terbaca
56. [x] **Klien 19 Des: alert "casing tertahan / dikerja lama"** (live 19 Des 13:45 WIB): run casing, bit ≥ 2 jam dalam rentang 40 ft (median 1 menit, episode berdekatan digabung, bukan di TD; washdown ±47 ft/jam tidak ikut). Bukti: durasi, interval, jam WIB, tarikan maks vs pick-up normal 3 jam sebelumnya, slack-off min vs normal (in-slips ≈ berat block tidak dihitung), pompa, litologi. WARNING bila overpull/set-down ≥ 20 klb, ≥ 4 jam, atau masih berlangsung. Ambang held_h / held_ft di "Ambang deteksi". KOTABATAK: 4.929–4.965 ft 2,4 jam (overpull ±46), 5.158–5.206 ft 2,1 jam (±37), 5.388–5.430 ft 6,5 jam 19 Des 06:25–12:54 (204 vs 136 klb, ±68)
57. [x] **Klien 19 Des: garis top formasi lebih jelas** (live 19 Des 13:45 WIB): garis marker formasi hitam solid 1,3 px (dulu coklat titik-titik 1 px), label 9 px tebal dengan latar putih; marker casing biru putus-putus 1,5 px
58. [x] **Klien 19 Des: parser tally casing rig 3 blok berdampingan** (live 19 Des 14:28 WIB; tally belum di-upload): tabel "NO | CT | LENGTH | COLLAR | ACCLTV" ×3 disusun ke bawah, berhenti di baris ringkasan ("2 EA CT", "NOTE", "TOTAL"); ID dari "Csg ID" di kepala lembar (peringatan bila beda dari ID API); nama sumur "WELL No : KTB583" dikenali sebagai singkatan KOTABATAK 00583 (KTB571 = sumur lain). File klien "5. Tally Casing 7 - KB 583 (rev1).xlsx" sheet "FS 5699": 150 komponen (FS, FC, 147 joint + marker 10,92 ft) = 5.702,6 ft (sama dengan Total String Length); sebelumnya 61 komponen / 4.520 ft
59. [x] **Klien 19 Des: garis GR hijau** (live 19 Des 14:28 WIB): kurva GR di track Casing Readiness #2E7D32 (dulu abu-abu gelap #3A4552); arsir sand GR < 75 tetap kuning
60. [x] **Klien 19 Des: skala resistivity dari sebaran data** (live 19 Des 14:28 WIB): sumbu log resistivity = persentil 1–99 % dibulatkan ke dekade (dulu otomatis min–maks). KOTABATAK: 98 % data 0,47–7,5 ohm.m dengan spike 1.000 → sumbu 0,1–10 (dulu 0,1–1.000); spike terpotong di tepi track
61. [x] **Klien 19 Des: kecepatan aktual RIH casing per joint** (live 19 Des 14:33 WIB): joint TIH run casing (trip performance 2 detik, unit joint), puncak = rata-rata gerak × peak_factor, dibanding garis batas surge RIH casing di kedalaman shoe casing. Titik magenta di track Kec. maks (merah = melewati batas, segitiga = pompa jalan / washdown, tidak dinilai); alert `rih_fast` (WARNING bila ≥ 1,2× batas atau ≥ 3 joint); baris ringkasan. KOTABATAK: 110 joint (82 di open hole), 0 di atas batas, puncak median open hole 43 ft/menit, 7 joint washdown; margin tersempit 3.700–4.200 ft (puncak 76 vs batas ±88). Waktu analisa 14,2 → 14,6 dtk
62. [x] **Klien 19 Des: block speed khusus casing** (live 19 Des): bila ada run casing, titik POOH aktual & garis batas swab disembunyikan bawaan (legend abu-abu, klik untuk memunculkan); pilihan legend disimpan di `inputs.leg` → ikut "Simpan peta" dan ekspor
63. [x] **Klien 19 Des: plot PDF / PowerPoint lebih besar, skema sumur kecil** (live 19 Des): track digambar ulang khusus ekspor 1.300 × 671 px (proporsi kotak 9,5 × 4,9 in, pixelRatio 3) sehingga mengisi kotak (dulu ±setengah lebar karena grafik layar hampir persegi); skema sumur 2,85 × 2,85 in (dulu 3,9 × 4,35, "hanya visual"); catatan wiper / break circulation di bawah skema; daftar alert dua kolom × 5 baris
64. [x] **Klien 19 Des: overpull / set-down setelah TD dihitung ulang per tarikan dari data 2 detik** (live 19 Des): detektor umum memakai rata-rata 60 detik untuk rentang Casing Readiness → bucket bercampur slips (±26 klb) & menarik (±127 klb) → pick-up "normal" ±78 klb dan tarikan biasa terbaca overpull +48 (KOTABATAK 4.036 / 4.115 / 4.722 ft, palsu). Sekarang `trip_pulls`: tarikan = |v| > 3 ft/mnt dan hookload > block + 15 klb, ≥ 14 dtk; tanpa 4 dtk awal & 6 dtk akhir; puncak/lembah rata-rata 4 dtk; acuan = median stabil 5 tarikan sebelumnya dengan arah & mode (putar/pompa) sama; ≥ 10 klbf dicatat, WARNING ≥ 20. Data 2 detik per run dimuat sekali (dipakai juga POOH, RIH casing, casing tertahan). KOTABATAK: run 1 POOH BHA 0 overpull / 1 set-down; run 2 3 overpull 20–24 klb saat back-ream 4.034–4.066 ft (30 rpm, 586 gpm) + 1 set-down; casing run 41 overpull / 75 set-down, terbanyak 4.404–5.438 ft (casing dikerja), terbesar 81 klb @ 4.867 ft
65. [x] **Klien 19 Des: overpull di detektor umum (Live Monitor, alert, laporan) per tarikan dari data 2 detik** (live 19 Des): Riwayat Event tidak berisi overpull otomatis (hanya manual / DDR); overpull otomatis dari detektor umum yang selalu memakai bucket ≥ 30 dtk (60 dtk untuk ±10 hari) → masalah sama dengan no. 64. `trip_pulls` dipindah ke `anomaly/pulls.py`; `compute()` memuat data 2 dtk (hookload, bit depth, rpm, flow) dan `detectors.run(pulls=…)` mengganti flag overpull; bukti "Hookload P/U x vs y klb (pick-up 5 tarikan sebelumnya, data 2 dtk)". Perbaikan `trip_pulls`: berat block setempat (kuantil 5 % per jam), tarikan = hookload > block + 30 klb, acuan hanya tarikan sebanding (≤ 60 mnt, ±300 ft, ≥ 60 % berat stabil). KOTABATAK 9–19 Des: overpull 14 → 17, semuanya saat casing dikerja 18–19 Des (4.860–5.427 ft); tidak ada lagi overpull saat trip BHA. Casing Readiness: run 1–2 0 overpull, 1 set-down 11 klb masing-masing; casing run 22 overpull / 35 set-down (4.427–5.162 dan 5.301–5.438 ft). Waktu: Casing Readiness ±15 → ±20 dtk; Live Monitor 3 jam ±1,2 → 1,4 dtk
66. [x] **Klien 19 Des: GR tanpa garis kuning; sand = arsiran antara kurva GR dan garis batas (GR < 75 API)** (live 19 Des): area kuning transparan dengan `areaStyle.origin` = batas, garis putus 75 API; GR tetap hijau.
67. [x] **Klien 19 Des: jendela pompa aman saat washdown casing (SPP 1200 psi → ppg; ECD 300/400/600 gpm vs PP / SFG / FG min)** (live 19 Des): `casing_map.pump_check`; ECD(x, q) = MW + APL annulus dari x ke permukaan / (0,052·TVD), casing 7" di lubang (model `hydraulics.annular_loss`, PV/YP dari Section). Per posisi shoe casing: flow aman maks (ECD ≤ FG min − 0,2 di seluruh open hole), flow min (ECD ≥ SFG), flow pada batas SPP rig (SPP = APL + c·q^1,8; c dikalibrasi dari SPP aktual run casing, 30 dtk, bagian atas open hole). Track baru "Flow aman (gpm)" + titik washdown aktual (oranye = melewati batas bila SPP di atas model ada di annulus). Garis "ECD washdown 300/400/600 gpm" di track ppg (bisa diubah: pump_q1–3) + baris ringkasan per flow. Alert `pump_window`: WARNING bila flow aman < 150 gpm, ADVISORY bila batas SPP rig melewati FG. Opsi: spp_limit 1200, pump_fg_margin 0,2, pump_min_gpm 150. KOTABATAK: 300 gpm ECD maks 11,95, 400 gpm 12,21 → melewati FG min − 0,2 mulai 5.460 ft (zona FG 11,29); 600 gpm 16,7 ppg (turbulen) melewati mulai 4.700 ft; flow aman ±490 gpm sampai 5.460 ft, 80 gpm di bawahnya. Router: data 2 dtk run kini juga memuat SPP.
68. [x] **Klien 19 Des: kalibrasi jendela pompa dari ECD terukur saat bor** (live 19 Des): `casing_map.ecd_factor` = median (ECD terukur − MW tabel per kedalaman) / ΔECD model drill string, dari profil bor per 5 ft (bit di dasar, flow > 200 gpm, > shoe + 100 ft, ≥ 30 titik), dibatasi 0,5–1,5; diterapkan ke APL di `pump_check` (flow aman, garis ECD 300/400/600 gpm, kalibrasi SPP). KOTABATAK: ×0,87 (585 titik, ±578 gpm, ΔECD 0,79 vs 0,92) → ECD maks 300 / 400 / 600 gpm 11,67 / 11,90 / 15,83. Titik washdown aktual dinilai pada titik grid ≥ posisi shoe casing (konservatif). ECD ⓥ tidak dipakai saat washdown (dilatih dengan drill string, fitur tanpa OD string, SPP casing tanpa nozzle/MWD).
69. [x] **Klien 19 Des: semua kurva resistivity di track Res** (live 19 Des): parser LAS / ASCII menyimpan `res_all` (semua kurva ohm.m kecuali lumpur RM/RMF/RMC, maks 16); track Res menggambar semua (phase P… garis penuh, attenuation A… putus; warna per spasi 16→40 in), sumbu log dari semua kurva; kurva utama alert tetap satu. Log yang sudah ter-upload hanya punya satu kurva → upload ulang LAS. KOTABATAK (ARC): P/A 16/22/28/40H; separasi terlihat di bawah ±4.700 ft.
70. [x] **Klien 19 Des: validasi forecast lookback (horizon andal maksimum ECD ⓥ)** (live 19 Des, backup `20261219_180130`, tag `sebelum-20261219s`): `core/fc_validate.py` + panel di halaman ECD Forecast. (1) Snapshot: setiap forecast yang dijalankan disimpan (tabel baru `forecast_snapshots`: jam mulai, rencana, model, garis waktu ECD, PWD terakhir) dan dinilai otomatis begitu PWD aktual masuk (real-time vs uji coba). (2) Uji bergulir historis: jam potong tiap 0,5–4 jam (pompa hidup, PWD valid sebelum & sesudah), horizon 4 jam, tiga skenario: model murni (ECD ⓥ dari parameter aktual per 30 dtk, kalibrasi dibekukan di T), rencana per jam dari data aktual (mesin forecast), parameter ditahan. (3) Metrik per horizon 0–30 / 30–60 mnt / 1–2 / 2–4 jam: MAE, RMSE, bias, R², % dalam ±0,2 ppg vs ECD tetap; PWD beku / di luar 7–20 / pompa mati tidak dinilai, dibandingkan pada jam bacaan PWD (sensor). (4) Horizon andal = ≥ 80 % dalam ±0,2 ppg berurutan; "lebih baik dari ECD tetap" = juga MAE < ECD tetap. Per sumur (GET /wells/{id}/forecast/validation, cache) dan semua sumur di latar belakang (GET /wells/forecast/validation/all?start=1, ±7 mnt, progres), dipisah sumur yang ikut data latih model. Hasil 27 sumur di luar data latih (±1.150 jam potong, tiap 2 jam): model murni 93 / 91 / 89 / 85 % dalam ±0,2 → andal 4 jam, lebih baik dari ECD tetap sampai 1 jam (1–2 jam MAE sama 0,128); rencana per jam 90 / 84 / 80 / 75 % → andal 1 jam (rencana per jam meratakan ROP dengan waktu sambung pipa dan RPM median 0 saat sliding → ECD terlalu rendah, bias −0,06–0,07). RMSE 0,3–0,5 jauh di atas MAE 0,1: ada sedikit meleset besar (ekor panjang).
71. [x] **Klien 19 Des: dasar ±0,2 ppg → toleransi validasi bisa diubah** (live 19 Des 18:36, tag `sebelum-20261219t`): ±0,2 bukan standar industri; target akurasi ditetapkan Engineering/RTO PHR (dokumen desain). Panel validasi: pilihan Toleransi (±0,05–0,3 ppg) dan Target (≥ 70–95 %), disimpan di browser; tabel selalu menampilkan % dalam ±0,05 / ±0,1 / ±0,2 untuk tiap skenario dan ECD tetap (`within_t`). Metrik & horizon andal dihitung ulang dari pasangan error yang tersimpan (per sumur dan semua sumur), tanpa uji ulang. Dasar angka: PWD KOTABATAK saat pompa stabil (> 300 gpm, ±1 bacaan/mnt) rentang 10 mnt median 0,11 ppg, p90 0,23; model murni KOTABATAK 0–30 mnt: ±0,05 44 %, ±0,1 72 %, ±0,2 93 % (ECD tetap 42 / 67 / 92 %).
72. [x] **Klien 20 Des: hookload vs depth saat trip + jam open hole** (live 20 Des 06:28, tag `sebelum-20261220a`): (a) Tripping Performance: grafik "Hookload vs depth" langsung tampil (Log vs depth tetap tersembunyi). Per stand, hanya sampel 2 dtk saat pipa bergerak searah trip (bit berpindah > 0,3 ft/dtk sebelum DAN sesudah sampel; KOTABATAK 14 Des 19:02:42 hookload 46,6 klb saat slips dipasang bukan set-down). TOH: median pick-up (median bergulir 5 stand per trip) + max per stand → overpull; TIH: median slack-off + min → set-down (drag lokal). Pilihan trip, tooltip, tabel 5 terbesar per arah (`hook_top`), field stand `hk_mv / hk_ext / hk_base / hk_xs`. KOTABATAK 14–16 Des: overpull maks 4,1 klb, set-down maks 4,7 klb (bersih). (b) Casing Readiness: jam open hole berhenti saat casing sampai dasar (run casing, pertama kali shoe ≥ terdalam − 5 ft dan terdalam ≥ TD − 150 ft) atau stop time manual; KOTABATAK 261,1 → 256,7 jam (casing di dasar 19 Des 22:24 WIB). Teks ringkasan / PDF menyebut batasnya.
73. [x] **Klien 20 Des (BEKA 0259 TIH 06:13–06:37): jam di Hookload vs depth + hookload vs waktu** (live 20 Des 06:51, tag `sebelum-20261220b`): jam WIB per stand di sisi kanan grafik (dijarangkan ±1/28 rentang kedalaman); skala hookload minimal 20 klb (sebelumnya otomatis 37–43 klb → set-down 1–2,5 klb tampak besar); stand di luar trip (trip −1) tidak digambar; grafik "Hookload vs waktu" untuk trip terpilih (GET /wells/{id}/trips/hookload: 2 dtk ≤ 6 jam, 10 dtk ≤ 24 jam) dengan bit depth, median dan min/max per stand; trip tunggal langsung terpilih; kotak arah tanpa data disembunyikan.
74. [x] **Klien 20 Des: PNG Hookload vs depth membawa tabel jam per stand** (live 20 Des 07:02, tag `sebelum-20261220c` frontend): tombol PNG grafik Hookload vs depth menambahkan tabel di bawah grafik (MD, jam WIB, median, max/min, overpull/set-down per stand, urut kedalaman; ≥ 10 klb merah, ⓟ = sambil memompa); baris banyak dibagi sampai 4 blok kolom (KOTABATAK TOH 86 stand = 3 blok). Jam WIB di kanan grafik (TODO 73) ikut tergambar. `EChart` / `downloadPng` menerima `pngTable` (dipakai ulang halaman lain bila perlu).
75. [x] **Klien 20 Des: drag terbaca sebagai garis (slack-off 42 → duduk 34 = drag 8)** (live 20 Des 07:12, tag `sebelum-20261220d` frontend): Hookload vs depth: min (TIH) / max (TOH) per stand disambung jadi garis kedua per trip; area antara garis median dan garis min/max diarsir (ungu = drag / set-down, merah = overpull; custom polygon); garis acuan berat block (`block_klb`, titik-titik) bila skala tidak perlu melebar > 1,5×; grafik hookload vs waktu: garis min/max + garis block. Ikut tergambar di PNG (tabel TODO 74 tetap).
76. [x] **Klien 20 Des: garis slack-off yang belok membaca drag (ganti TODO 75)** (live 20 Des 08:22, tag `sebelum-20261220e` frontend): satu garis slack-off (TIH) / pick-up (TOH) = median bergulir 5 stand; di stand dengan drag / overpull ≥ 5 klb (`BEND_KLB`, ±2× noise per stand) garis belok ke min / max stand itu (42 → 34 → 42) dengan titik + label "−8,4" / "+x". Garis min/max kedua dan arsiran dihapus (klien: cukup di tabel); tabel PNG merah ≥ 5 klb; garis block tetap; grafik hookload vs waktu: min/max kembali titik.
77. [x] **Klien 20 Des: well schematic gaya HTML klien (formation marker, catatan/highlight, zona)** (live 20 Des 08:41, tag `sebelum-20261220f`): pipa tebal + halo; open hole diwarnai per zona PPFG (normal / collapse SFG > MW / low FG / depleted ΔP > batas; `schematic.zones` dari alert diff/collapse/loss sebelum dipangkas) + legenda; callout 2 baris (KOP + build ke inc di MD, shoe + TVD + vertikal sejak, top depleted + PP min, TD + TVD + inc; inc maks hanya bila > 50 ft dari TD); top formasi wellplan sebagai tanda kecil (label dijarangkan); catatan / highlight pengguna (MD + teks ≤ 120 + warna, maks 30) di bawah kolom catatan, tersimpan di `notes.sch` peta (`_clean_notes`), tetap saat analisa ulang, ikut PNG/PDF/PowerPoint. Label disusun bertingkat dengan garis penunjuk (sumur horizontal: TD, top depleted, catatan berdekatan). Uji: `test_schematic_notes_cleaned`.
78. [x] **Klien 20 Des: track ppg terlalu kecil, overbalance seperti HTML, batas drag/overpull diatur sendiri** (live 20 Des 08:58, tag `sebelum-20261220g`): Casing Readiness: track ppg 1,3 → 2,2× tinggi, garis PP/FG/SFG/MW/ECD lebih tebal; profil ECD washdown 300/400/600 gpm pindah ke track sendiri "ECD washdown (ppg)" dengan acuan FG/SFG/PP; track baru "Overbalance (psi)" = `tracks.dp` (0,052 × (MW − PP) × TVD) dengan garis batas `dp_limit` dan arsir oranye di atas batas (KOTABATAK maks 1.036 psi di ujung open hole). Tripping Performance: batas drag dan overpull masing-masing di Atur target (`drag_klb`, `overpull_klb`, bawaan 5 klb, Admin), dipakai untuk belokan garis dan merah di tabel/PNG. Uji: `test_drag_overpull_limits_in_targets`.
79. [x] **Klien 20 Des: kualitas data sumur shadow / case di kartu Kesiapan training** (live 20 Des 13:29, tag `sebelum-20261220h` frontend): `useReadiness` mengecek sumur shadow dan case sesudah train / blind; baris di bawah garis pemisah dengan keterangan "cek kualitas saja, tidak ikut training"; ringkasan Siap / Kurang lengkap / Tidak bisa dipakai hanya train / blind; tombol Mulai training hanya menunggu cek train / blind (`busyTrain`). Hanya frontend.
80. [x] **Klien 20 Des: nama sumbu track Casing Readiness saling bertabrakan** (live 20 Des 13:41, tag `sebelum-20261220i` frontend): `fitName` di `CasingMap.tsx`: satuan ke baris kedua (pisah di " (" atau spasi terakhir), ukuran huruf 7–11 px menyesuaikan tinggi track, nameGap 46; margin kiri grid 60 → 76 px. Hanya frontend.
81. [x] **Klien 20 Des: grafik snapshot forecast vs PWD aktual untuk laporan tiap 2 jam** (live 20 Des 13:55, tag `sebelum-20261220j`): `GET /wells/{wid}/forecast/snapshots/{sid}` + `fc_validate.snapshot_compare` (seluruh panjang ramalan, tidak dibatasi horizon validasi): kurva ramalan tersimpan, PWD valid 1 jam sebelum jam mulai sampai data terakhir, ringkasan (MAE, bias, % dalam ±tol, MAE ECD tetap) dan tabel per jam. Panel Validasi forecast: klik baris snapshot → grafik (pita ±tol, garis ECD tetap, jam mulai / data terakhir) + tabel per jam (selisih > tol merah) yang ikut PNG + rencana snapshot. Uji: `test_snapshot_compare_hourly`. Contoh BEKA 0259 jam mulai 20 Des 11:00 (uji, tidak disimpan): MAE 0,21 ppg, bias −0,21 (model terlalu rendah di 17,5"), ECD tetap 0,15.
82. [x] **Klien 20 Des: PNG laporan "eye catching" (prediksi terbaru & prediksi vs aktual)** (live 20 Des 14:21, tag `sebelum-20261220k` frontend): `components/reportPng.ts` 1920 × 1080: header gradasi (judul, rig / sumur, jam, logo Pengaturan), 4 kotak KPI berwarna (hijau / kuning / merah), grafik digambar ulang offscreen dengan huruf besar, kaki (model, rencana / PPFG, jam unduh). Tombol "PNG laporan": (a) ECD Forecast: ECD prediksi tebal + P10–P90, PWD aktual, MW, FG, PP / batas bawah, pin ECD maks, panel bit depth; KPI ECD maks, margin terkecil, angka di akhir rencana, akhir rencana; (b) snapshot di Validasi forecast: PWD aktual vs prediksi + pita ±tol + ECD tetap, jam meleset diarsir merah, batang selisih per jam (custom series, sejajar sumbu waktu); KPI selisih rata-rata, arah, % dalam ±tol, dibanding ECD tetap. Klien: latar tidak harus hitam, garis jelas. Hanya frontend.
83. [x] **Klien 20 Des: label garis ungu PNG laporan prediksi** (live 20 Des 14:38, tag `sebelum-20261220l` frontend): "PP / batas bawah" → "Batas bawah (PP/SFG)" (EN "Lower bound (PP/SFG)"); garisnya = maks(PP, SFG), di BEKA 0259 17,5" berasal dari SFG ±11,5 ppg. Hanya frontend.
84. [x] **Klien 20 Des: ECD terukur di Mud weight window "ngruwel" / tidak nyambung** (live 20 Des 15:05, tag `sebelum-20261220m`): `fc.pwd_by_depth` → `pwd_depth` di hasil forecast: PWD valid (pompa hidup, bit di dasar < 30 ft, tidak beku) sepanjang section sejak `from_md` (riwayat 72 jam), di kedalaman sensor (bit − offset), median + P10–P90 per 10 ft, bacaan terakhir (median 10 mnt = ringkasan). WindowChart: garis median + pita, titik mentah kecil transparan, label "PWD terakhir … · sensor … ft (bit …) · jam", catatan celah PWD terakhir → bit (offset sensor; PWD belum ter-upload). Uji: `test_pwd_by_depth_bins_on_bottom_only`. BEKA 0259 14:14: PWD 9,64 @ sensor 692 ft (bit 774, 13:40), celah 129 ft ke bit 821.
85. [x] **Klien 21 Des: TOH BEKA 0259 garis pick-up hanya lurus pendek; garis target stand/jam tidak muncul** (live 21 Des 22:20, tag `sebelum-20261220n`): ambang gerak pipa `move_ft_s` 0,3 → 0,1 ft/dtk (cabut pelan median 0,19 ft/dtk; 9/18 → 18/18 stand punya pick-up, cocok Excel klien ±1 klb). Grafik stand/jam, in-slip, moving per kedalaman: batas sumbu Y ikut target (×1,1; markLine tidak memperlebar sumbu, target rig 12,4 vs data maks ±7). Uji: `test_slow_pooh_has_pickup_every_stand`.
86. [x] **Klien 22 Des: overpull 107,6 klb di 1.059 ft = break-over, bukan overpull; Interpretation masih bahasa Indonesia di mode EN** (live 22 Des 15:14, tag `sebelum-20261220o`): `breakover_ft` 6: gerak 6 ft pertama tiap segmen out-of-slip tidak masuk pick-up/slack-off dan max/min (block position: 66 → 110,9 klb di block 5,5–9,5 ft, stabil 88–89 klb mulai ±11 ft). TOH 21 Des: 1.059 ft 19,3 → 6,7; 1.000 17,6 → 11,0; 1.178 14,9 → 8,4; 943 tetap 14,5 (berhenti di tengah stand lalu ditarik lagi). Frontend `srvText`: catatan & peringatan backend diterjemahkan (teks tetap = kunci kamus, teks berangka lewat pola). Uji: `test_breakover_peak_not_overpull`.
87. [x] **Klien 24 Des: garis pick-up belum halus seperti Excel manual; impor T&D SLB / Halliburton; legend AM/PM tertutup label shoe** (live 25 Des 05:21, tag `sebelum-20261220p`, backup `backups/20261225_051623`): `pu_win_ft` 20: pick-up / slack-off per stand = median hookload saat gerak 6–20 ft sesudah slips (seperti bacaan block 6–20 ft di lapangan; < 3 sampel → median seluruh gerak), max / min tetap dari seluruh gerak stand. Grafik Hookload vs depth: garis = median bergulir 5 stand saja (tidak belok ke max), overpull / drag = titik berangka (BEKA 0259 943 ft: zig-zag 86,7 → 101,2 → 84,2 hilang; 5 overpull terbesar tetap). `ingest/tnd_excel.py`: workbook T&D (.xlsm: Tripping Load Analysis FF 0,2–0,5 Trip In/Out + Rotate Off Bottom, Drilling Data PU/SO/ROT, Tripping Data) dan WellPlan Drag (.xlsx, blok per FF, baris Calibrate → offset awal); kolom torsi / buckling diabaikan. Tabel baru `tnd_refs`, `GET/POST /wells/{wid}/tnd`, `PUT/DELETE /wells/{wid}/tnd/{id}` (izin well_edit, audit). Kurva model putus-putus + label FF, titik drilling / catatan trip, offset kalibrasi per operasi. Legend grafik stand/jam, in-slip, moving ke tengah; label shoe di dalam plot sepanjang garis. Uji: `test_pickup_read_in_block_window`, `test_tnd_excel.py`.
88. [x] **Klien 22/24 Des: pita keyakinan forecast (Forecast Confidence) & penanda anomali** (live 25 Des 05:35, tag `sebelum-20261220q`): pita P10–P90 empiris `fc.BAND_*` diperbarui dari uji mundur 22 Des (1.160 jam mulai, 28 sumur di luar data latih v10, bobot sama per sumur; 2 jam −0,18/+0,33, cakupan tahan-satu-sumur 79%; pita lama 12 Des mencakup 85% data ini; titik 9 jam tetap dari uji 12 Des). Snapshot forecast vs PWD: `fc_validate.outside_band` / `band_runs` → pita di sekitar ramalan tersimpan, PWD di atas / di bawah pita, periode ≥ 3 bacaan berurutan (jam, lama, PWD ekstrem, lewat tepi pita, kemungkinan penyebab; ≥ 1,5 ppg = PWD bermasalah), `summary.in_band`. Grafik & PNG laporan snapshot: garis pita ungu, titik merah / biru. Footer PNG forecast: "rentang P10–P90 empiris" (dulu "= ketidakpastian model"). BEKA 0259: snapshot 24 Des 05:15 WIB 93–96% dalam pita, 07:27 30% (PWD di atas pita 07:47–07:59, 08:37–09:12). Uji: `test_snapshot_band_and_anomalies`.
89. [x] **Klien 24 Des: forecast BEKA 0259 07:27 turun 0,44 ppg padahal PWD tetap ±9,5** (live 25 Des 06:42, tag `sebelum-20261220r`): penyebab = ROP acuan dari satu sampel 30 dtk saat pompa baru naik (07:13: ROP 432, flow 265 dari 703 gpm, WOB 64, sesudah hole depth melompat 1.828 → 1.896 ft; rata-rata ROP jendela 4,8 ft/jam) → cutting acuan semu, rencana ROP 115 terbaca cutting berkurang. `ref_rop_mode` "mean" (bawaan): ROP bor acuan hanya dari ≥ 10 sampel bor dengan flow ≥ 80% acuan; muatan cutting acuan `rop_cut` = rata-rata ROP selama pompa hidup (menit tanpa bor = 0); `hold_plan` (isian 'lanjut seperti 1 jam terakhir' & uji ditahan) memakai rop_cut. Uji mundur 30 sumur di luar data latih (step 2 jam, horizon 4 jam): rencana per jam MAE 0,157 → 0,133 (2–4 jam 0,171 → 0,143; 21 sumur lebih baik, 1 lebih buruk BNKO 565), ditahan 0,125 → 0,124; BEKA 0259 07:27 dalam ±0,2: 21% → 87%. Pita P10–P90 dihitung ulang dari uji ini (1.222 jam mulai, 30 sumur, median ±0,02; 2 jam −0,21/+0,20, cakupan tahan-satu-sumur 80%; titik 9 jam diperpanjang). Header Rencana operasi menampilkan rop_cut. Uji: `test_cuttings_reference_is_time_average_and_ignores_rop_spike`.

**Data yang perlu dilengkapi:**
- [ ] Survey (Rec 07) lanjutan: MANGGA 0004 (berhenti 752 ft, data sampai 4.907), BEKA-254 (3.670 / 4.962), BLSO-717 (363 / 1.026); GULA0010 belum ada
- [ ] KOPAR 51: file MW (Rec 04) dari klien; tanpa itu ECD tidak bisa dihitung
- [ ] Approve PPFG kelima sumur baru (masih draft)
- [ ] Isi Section & lubang kelima sumur baru + KIRA 003, sebelum training ulang
- [ ] AMPUH 035: TD terbaca 6.013 ft, survey 5.956 ft
- [ ] Klien: caliper log .LAS (g), file tally BDSI 60 (o), LAS LWD / export ulang Rec 08 (m), gambar poin e


> **Tahap sekarang: pembangunan sistem v0.1 (21 Nov 2026).** Dokumen sudah dipindah ke `docs/`. Pembangunan dimulai atas permintaan user.
>
> **Status implementasi v0.1** (cara jalan: [`SETUP.md`](SETUP.md))
> - [x] Docker Compose: `db` (TimescaleDB pg16), `backend` (FastAPI + ML), `frontend` (React + nginx), opsional `jupyter`
> - [x] Ingest 4 format (Navita LAS/CSV, rig LAS/CSV, zip): upload, folder pantau `data/inbox/<sumur>/`, CLI `python -m app.cli import`
> - [x] QC per file, kelengkapan 5 record, timeline cakupan, QC sign-off
> - [x] PPFG berversi (draft → approved, koreksi lewat salinan); MW effective-from hole depth; survey → TVD/inc
> - [x] Operating state (DRILL_ROT/SLIDE/REAM/WASH/CIRC/TRIP/STATIC), fitur permukaan saja
> - [x] Training A–D (MW-only, persistence, RF, XGB, LGBM): LOWO + blind tetap, metrik lengkap + CI bootstrap per sumur, per state + CLEAN-OUT, promotion gate 6/6, shadow/production/rollback
> - [x] Margin bit & open hole, alert NORMAL…CRITICAL/UNAVAILABLE + low confidence
> - [x] Detektor: pack-off, torque, overpull, tag, **lonjakan ECD ⓥ**, residual, loss, influx, differential, MW statis; mode cut-off + lead time
> - [x] 11 halaman UI sesuai mockup, login lokal + peran + audit log, laporan (Excel/cetak, narasi AI opsional)
> - [x] Backup/restore + tutorial migrasi server
> - [x] Uji ingest GW339 (17 file: Rec 01/02 time+depth, 03, 04, 07) dan PDSI 53.2 (LAS rig): semua OK
> - [x] Temuan: LAS rig menulis 0 sebagai -999.25 (identik dengan CSV pasangannya) → parser mengisi 0 untuk channel operasional
> - [ ] **Tanya klien:** file GW339 `export_las_record_02_20-11-2026_110648` (Rec 02 depth) ber-WID `P_BLSE27_0003HW_MSF`, bukan GW-339. File salah folder atau label Navita?
> - [x] **Ingest 9 sumur training (22 Nov 2026)**: ACS26, BDSI 18/19/21/61, BEKA-253/254/255, GW336 — 94 file. BEKA hanya file LAS (CSV identik); Rec 08 dilewati (opsional).
> - [x] **Training ecd-rf v1 (candidate)**, train 5 sumur berlabel, uji blind = GW339 (sumur case, interval ber-PWD). Model dipilih dari LOWO, blind hanya dilaporkan.
>
>   | Eksperimen | MAE LOWO (ppg) | MAE blind GW339 | ±0,1 ppg (blind) |
>   |---|---|---|---|
>   | A · MW-only | 0,289 | 0,429 | 8 % |
>   | **B · RF (terpilih)** | **0,263** | 0,333 | 16 % |
>   | C · XGBoost | 0,319 | 0,316 | 16 % |
>   | D · LightGBM | 0,267 | 0,313 | 14 % |
>   | A · Persistence (pakai ECD terukur sebelumnya, pembanding saja) | 0,026 | 0,130 | 67 % |
>
>   LOWO per sumur (RF): ACS26 0,22 · BDSI 61 0,24 · BDSI 19 0,31 · BDSI 21 0,37 · BDSI 18 0,47. Interval 90 % ≈ −0,48…+0,52 ppg (residual LOWO). RF vs LGBM berbeda di bawah noise seed (±0,02–0,03).
> - [x] Perbaikan hasil pengujian 22 Nov (26 test lulus: `docker compose exec backend pytest -q`):
>   - parser: file 400 MB memakan RAM 4,2 GB → 1,5 GB (baca numerik langsung, per potongan)
>   - parser: Rec 08 ASCII sempat terbaca Rec 01 (data LWD tercampur ke data rig BDSI 19) → deteksi record dari nama file
>   - parser: header ASCII bersatuan (`Mud Flow In (gpm)`) tidak terpetakan → flow-in BDSI 19/21 hilang, label ECD tidak terpakai
>   - parser: file kosong (hanya header) dilewati dengan pesan jelas; Rec 03 basis waktu tidak lagi membuat versi PPFG
>   - ML: target ΔECD = ECD − MW (pohon tidak bisa ekstrapolasi ECD absolut ke MW sumur lain); hyperparameter diregularisasi
>   - ML: pemilihan model dari LOWO, bukan dari sumur blind (blind = data uji); baris tanpa MW tidak dipakai training
>   - ML/alert: MW kosong → ECD ⓥ kosong dan level **UNAVAILABLE** (sebelumnya MW diisi median, level NORMAL)
>   - detektor/alert dihitung di resolusi tetap 30 dtk (sebelumnya berubah mengikuti zoom grafik; tampilan 7 hari error 500)
>   - detektor loss: flow out % kecil (2 → 1 %) tidak lagi dianggap loss; satu indikator = ADVISORY, flow out + pit = WARNING
>   - Overview 9,7 → 2,4 dtk (query rentang waktu lewat primary key)
> - [x] PDSI 53.2: MW 10,2 ppg dimasukkan manual dari laporan stuck PHR (slide 14), file `data/inbox/PDSI 53.2/MW_manual_laporan_stuck_record_04.csv`. Cut-off 12:00 7 Nov: ECD ⓥ 10,8–11,2 ppg, Tag/set-down berulang 3.750–3.830 ft (sesuai kronologi "got tag 8 klbs").
> - [ ] **Data yang perlu diminta ke klien:**
>   - BEKA-253/254/255: **Rec 04 (MW)**. Ada ±22.800 titik ECD terukur, tetapi tidak bisa dipakai training tanpa MW.
>   - GW336: semua file **Rec 01/02 basis waktu kosong** (hanya header). Perlu download ulang.
>   - BDSI 61 Rec 02 10–16 Nov, ACS26 Rec 02 11–14 Nov, Rec 03 basis waktu BDSI 18/61: file kosong.
>   - BDSI 61: tidak ada Rec 07 (survey); TVD dari kanal rig, inklinasi kosong.
>   - BDSI 60 (blind tetap) belum ada. PDF BEKA-255 berlabel "BDSI-60_BEKA-255": konfirmasi apakah BDSI 60 = rig, dan sumur blind mana yang dimaksud.
> - [ ] Ingest BDSI 60 (blind tetap) lalu training ulang; isi gate review/shadow/threshold/rollback
> - [ ] Kalibrasi ambang detektor bersama klien (GW339 19–20 Nov: WARNING ±750 mnt dari 2.770 mnt data; pack-off & tag paling sering)
> - [ ] Approve PPFG GW339 v1 (Geomechanics) + isi shoe MD tiap sumur agar margin keluar
> - [ ] Baseline hidraulik (tunggu A14), E LSTM, F hybrid, SHAP, drift monitor

Klien meminta fokus pada **2 kasus** sebelum analisa real-time awal Desember 2026. Sesuai [PHR 12.3], keduanya dikerjakan sebagai **studi retrospektif offline di Fase 2** setelah data readiness. Classifier stuck pipe **tidak** dibangun sebelum label cukup.

| Kasus | Sifat | Pertanyaan | Data |
|---|---|---|---|
| **PDSI 53.2 · BLSE-57 HW MSF** | past (stuck 7 Nov 14:50 @5.051 ft) | dengan cut-off 12:00 7 Nov, apakah indikasi abnormal terlihat, dan **sejak jam berapa**? | 1 LAS + CSV (6 Nov 07:45 – 10 Nov), **tanpa ECD**, TVD = 0; laporan PPTX + foto cutting |
| **GW339 · BLSE-056** | present (sloughing / partial pack-off cleanout 6-1/8") | apakah sistem mengenali perubahan risiko sebelum gangguan teridentifikasi? | Rec 01/02 time (27 Okt – 20 Nov) + depth, Rec 03/04/07, file harian 20 Nov (**ECD kosong**); Proposal GW339 |

Urutan kerja setelah gate Fase 0:
- [ ] **P1 (Fase 1)** Data readiness 5 record untuk 9 sumur training + 2 sumur uji: ingest, data dictionary, QC report, time–depth alignment, operating state, katalog event awal.
- [ ] **P2 (Fase 2)** Baseline MW-only (+ hidraulik bila reologi tersedia) + RF/XGB/LGBM, grouped CV per sumur + blind tetap. Hasilnya dipakai sebagai ECD ⓥ untuk PDSI 53.2, GW337, dan GW339 run 6-1/8".
- [ ] **P3 (Fase 2, K4 offline)** Studi kasus PDSI 53.2: katalog event, cut-off 12:00, indikator + risk score, lead time & false alarm/hari.
- [ ] **P4 (Fase 2, K4 offline)** Studi kasus GW339 mengikuti Proposal GW339 (desain Lampiran D.2): data ≥ 24–48 j sebelum indikasi pertama s.d. POOH; baseline hidraulik vs residual ML vs anomali multivariat; uji sensitivitas MW hanya setelah reologi/PPFG tervalidasi.
- [ ] **P5 (Fase 2 → 3)** Dashboard minimum untuk shadow: Live Monitor, Data & Upload, Formasi & FG, Riwayat Event, Analisis Anomali (+ Login, Overview).
- [ ] **P6 (Fase 2)** Laporan + slide studi kasus 53.2 & GW339 (narasi AI, dikonfirmasi klien/koordinator).

---

### 0.00000 Posisi aplikasi & prioritas (keputusan klien 22 Nov 2026)

- Aplikasi = **lapisan analisa di atas Navita**, bukan pengganti tampilan realtime. Alasan klien: selalu ada delay karena file harus diekspor/didownload lalu dimasukkan, dan Navita sudah punya realtime.
- Fokus nilai tambah: ECD ⓥ, estimasi bending / side force / hookload model, margin PPFG, deteksi anomali, studi kasus, laporan. Live Monitor tetap ada sebagai tampilan **hasil analisa near-realtime**.
- [x] Panduan (Batasan "Lapisan analisa di atas Navita", teks Live Monitor, syarat aliran data), README §1/§5.1 diperbarui.
- [x] Bending: inti dipindah ke `backend/app/core/bending.py` (+ 9 test), katalog `backend/app/bending_catalog.json` (nominal API; DC 8-1/4" untuk 12-1/4", DC 7" untuk 8-1/2" sesuai klien) + preset per section, runs per sumur "mulai hole depth X" (seperti MW Rec 04). Script `tools/bending` memakai modul yang sama.
- [x] Rencana integrasi ke aplikasi: `docs/BENDING_INTEGRATION.md` (tabel, API, UI, hak akses).
- [ ] Tanya klien: Navita bisa ekspor otomatis terjadwal / WITSML? Navita bisa import channel LAS (untuk menampilkan ECD ⓥ & bending di Navita)?
- [ ] **Peran user (ditunda, menunggu klien):** sementara hanya akun `admin`. Opsi yang ditawarkan: (1) dua peran Admin + User (user: lihat, analisa, ack alert, laporan, event Draft; tidak bisa ubah data/PPFG/model/threshold/akun), (2) jalan tengah (Admin + User tampil, 9 peran proposal tetap ada), (3) tetap 9 peran sesuai proposal Bab 10. Catatan: dua peran menyimpang dari persetujuan berlapis proposal (PPFG oleh Geomech, threshold oleh Drilling Eng + HSE).
- [ ] **Section per sumur (dari klien):** bit size + kedalaman dari–sampai / casing shoe (mis. BDSI 61: 17-1/2", 12-1/4", 8-1/2"). Belum ada di DB untuk sumur mana pun. Uji LOWO BDSI 61: MAE 0,33–0,58 ppg di 0–2.000 ft vs 0,16–0,19 ppg di 2.000–6.000 ft. Rencana: hole size / celah annulus jadi input model + metrik per section di Model ML; entri sama dengan "String & Lubang" (bending).
- [ ] **Simulasi what-if ECD (permintaan klien 24 Nov):** mode 1 = ECD ⓥ pada parameter normal (sudah ada). Mode 2 = geser flow / RPM / WOB (sebab, bisa dikontrol) → respons ECD, SPP, torsi (akibat). Model ML murni TIDAK layak: uji BDSI 61 flow +10% → ECD prediksi −0,04 ppg (arah salah), ROP tanpa efek. Rencana hibrid: hidraulika annulus (Bingham/power-law, PV/YP spek per section karena selalu on-spec), hole size + OD string (katalog bending), cutting load dari ROP (WOB→ROP dari data), efek RPM; dikalibrasi ke ECD/SPP terukur. Butuh dari klien: PV/YP spek + hole size per section, (opsional) TFA nozzle untuk SPP.
- [ ] **Ramalan ECD ke depan (permintaan klien 24 Nov, prioritas baru):** klien: hampir semua run PHR sudah punya ECD terukur, jadi nowcast kurang bernilai; minta prediksi 4–12 jam ke depan seperti T&D tapi time-based, untuk review/alert siaga. Uji ramalan deret waktu murni (ECD + parameter sekarang → ECD t+h, RF, uji BDSI 61): MAE 15 mnt 0,35 / 1 jam 0,36 / 4 jam 0,40 ppg vs "ECD tetap" 0,08 / 0,11 / 0,18 → TIDAK layak (arah benar hanya ~68%). Rencana: **ECD roadmap berbasis rencana** = input rencana operasi (target depth & jam, flow, RPM, ROP/WOB, MW, trip) → ECD per waktu/kedalaman (hidraulika + ECD ⓥ) dibandingkan FG PPFG di kedalaman yang akan dibor → alert margin ke depan; dikoreksi terus dengan ECD terukur saat ini (bias sumur). Butuh dari klien: format rencana (DDR plan / program bor), PV/YP spek, hole size.
  - Uji mundur prototipe roadmap (24 Nov, BDSI 61 tidak ikut training, 98 titik mulai tiap 2 jam, koreksi bias dari ECD terukur 1 jam sebelum T, MW sesuai aktual): MAE 6 jam 0,10–0,13 ppg / 12 jam 0,11–0,14 ppg ≈ "ECD tetap" (0,13 / 0,16); unggul di **ECD maksimum jendela** (relevan untuk alert): error 0,27 vs 0,35 (6 jam), 0,32 vs 0,48 (12 jam). Rencana kasar (median flow/RPM + kedalaman linear) hampir sama dengan rencana sempurna → rencana tidak perlu detail. Belum pakai hidraulika/hole size; baru 1 sumur uji.
- [x] **Langkah 1 – ECD beku (24 Nov):** `features.stale_ecd_mask` → kolom `ecd_stale` (nilai ditahan sejak pompa mati sampai alat kirim nilai baru; ±5–7 mnt setelah pompa hidup, update normal tiap 1–2 mnt). Dipakai di alert/margin (`alerts.classify`) dan kalibrasi ramalan. **Tidak** dibuang dari label training: uji LOWO 5 sumur MAE 0,303 → 0,320 bila dibuang.
- [x] **Langkah 2 – modul ramalan `backend/app/core/forecast.py` (+12 test, total 51):** rencana (segmen drill/circ/static: to_md, hours, flow, RPM, WOB, ROP, MW) → garis waktu 30 dtk dengan sambung pipa (default dari data sumur: `connection_stats`), ESD saat pompa mati, respons flow (APL×(Q/Q0)^0,6), RPM (+5%/100 rpm), WOB→ROP→cutting (lag 30 mnt), koreksi bias dari ECD terukur 1 jam terakhir, margin PPFG + level alert, varian tanpa sambung pipa, `plan_from_actual`, `backtest`.
  - Uji mundur 5 sumur (model tanpa sumur uji, potong tiap 4 jam): MAE median 6 jam 0,13 / 12 jam 0,14 ppg ≈ "ECD tetap" (0,12 / 0,15); error ECD-maks median 0,29 / 0,42 vs 0,35 / 0,50, lebih baik di 72% / 75% jam potong. Per sumur: BDSI 61 & ACS26 lebih baik, BDSI 19 & 21 rata-rata lebih buruk.
  - Respons data asli (2 jam): flow ±10% → ±0,02 ppg (kadang terbalik saat ROP tinggi karena flow tinggi mengencerkan cutting), RPM +30% → +0,002, WOB +30% → +0,035 (s.d. 0,17). Besaran masih sementara (n, k, hole size 8,5", transport 0,6) sampai PV/YP + hole size dari klien.
- [x] **Langkah 3 – halaman 7 · Ramalan ECD (24 Nov):** API `GET /api/wells/{id}/forecast/init` (acuan + rencana awal: dari data aktual per jam bila ada / "lanjut bor"), `POST /api/wells/{id}/forecast` (timeline, varian tanpa sambung pipa, ringkasan, `reveal` = data asli + metrik). Semua peran login (hanya menghitung). Form segmen, tombol coba-coba (Flow ±10%, RPM ±20%, WOB ±20%, MW ±0,1), sambung pipa, ukuran lubang, pilihan PPFG (draft boleh untuk uji coba, dengan banner peringatan), grafik ECD + MW + FG + batas bawah + kedalaman. Panduan: menu, cara, 2 batasan. Hole depth acuan memakai `hole_reached` (tahan glitch).
  - Contoh: BDSI 61 30 Okt 10:00 + 6 jam: meleset 0,056 vs "ECD tetap" 0,099 ppg; ECD maks 11,95 vs asli 11,99. GW339 4 Nov 10:00 (PPFG draft): ADVISORY 12:43 statis vs PP 0,39 ppg; meleset 0,16 vs 0,26.
  - Catatan data: hole depth GW339 punya lonjakan yang bertahan (9.909 ft mulai ±17 Nov, padahal TD ±5.650 ft) → acuan ramalan di periode itu salah; perlu cek data Rec 01 GW339.
- [x] **Langkah 4 – hidraulika annulus (24 Nov):** `backend/app/core/hydraulics.py` (power-law dari PV/YP, laminar/transisi/turbulen API RP 13D, string dari preset katalog bending per ukuran lubang, ID casing di atas shoe, +6 test; total 57). Di ramalan: respons flow = APL(Q)/APL(Q acuan); dasar "hyd" = hidraulika × faktor kalibrasi ke ECD terukur (default) atau "ml". **Aktif hanya bila PV & YP diisi.** UI: input PV, YP, ID casing, dasar; kartu Hidraulika (n, K, laminar/turbulen, faktor kalibrasi). Tombol "Ramal ke depan →" di Live Monitor.
  - Uji mundur 5 sumur (PV/YP contoh 15/15, lubang 8,5" untuk semua section): MAE median 6 jam 0,141 (= sementara), 12 jam 0,149 (sementara 0,141); ECD-maks 6 jam 0,242 vs 0,273, lebih baik dari "ECD tetap" di 80% jam potong (sementara 72%). Tanpa transisi API, flow +30% bisa → +1 ppg (diperbaiki).
  - BDSI 61 30 Okt 10:00 (3.589 ft): rugi gesek hitungan 2,14 ppg (8,5", turbulen) / 0,10 ppg (12-1/4", laminar) vs terukur 0,58 → **ukuran lubang + PV/YP asli menentukan besar respons flow**. Faktor kalibrasi ditampilkan sebagai indikator kecocokan.
- [x] **Langkah 5 – data section per sumur (24 Nov):** kolom JSON `wells.sections` (`core/sections.py`, validasi + `section_at`), API `GET/PUT /api/wells/{id}/sections` (edit: izin `well_edit`, audit), kartu "Section & lubang" di Data & Upload (mulai hole depth, lubang, shoe casing, ID casing, string katalog, PV, YP, catatan). Ramalan otomatis memakai section aktif di jam mulai (lubang, casing, preset string, PV/YP, shoe). Tool joint di geometri hidraulika (1,5 ft per joint; DP 5" TJ 6-5/8" menambah rugi gesek ±11%). +8 test (total 65). Belum ada data section asli di sumur mana pun (data UJI BDSI 61 sudah dihapus).
- [x] **Data klien "Data Sumur Training.xlsx" (24 Nov):** section 9 sumur diisi (shoe = awal section, ID casing otomatis, PV/YP belum ada); kedalaman batas section cocok dengan hole depth di data (selisih 0–4 ft). MW BEKA-253 (13 titik) & BEKA-254 (15 titik) dari Sheet2 dimasukkan (remark sumber, audit `mw_manual`). Catatan klien: TD 8-1/2" BDSI 18/19 kosong; BEKA-255 TD di file 4.141 ft vs data 4.470 ft; MW BEKA-255 belum ada.
- [ ] **MW BEKA-254 diragukan:** section 17-1/2"–12-1/4" atas MW sheet 10,0 ppg tetapi ECD terukur 9,0–9,9 (ECD < MW, tidak mungkin saat pompa hidup); 8-1/2" ECD−MW 0,8–1,5 (sumur lain ±0,5). Konfirmasi ke klien (MW aktual per kedalaman / mud report). Jangan dipakai training dulu.
- [x] **Ukuran lubang sebagai fitur ML — DITOLAK (uji LOWO 24 Nov, RF):** 5 sumur dasar 0,236 → +hole_size 0,268 → +hole_size+kec. annulus+panjang OH 0,257 ppg. +BEKA-253: netral (0,240); +BEKA-254: memburuk (0,276). Model aktif v1 tetap; kolom `hole_size` dihitung di `add_features` (dari `wells.sections`) tetapi tidak masuk FEATURES. Ulangi bila sumur ≥ 10.
- [x] **Uji mundur ramalan dengan lubang section (24 Nov, 75 jam potong):** memakai lubang asli untuk respons cutting membuat 12-1/4" memburuk (MAE 0,167 → 0,253) karena beban cutting ∝ luas lubang → respons cutting dikunci ke kalibrasi 8,5" (`cut_hole_size`), lubang asli hanya untuk hidraulika. Hasil 6 jam: lama MAE 0,141 / ECD-maks 0,273; lubang section + hidraulika PV/YP 15/15: 0,136 / **0,243** (79% jam potong lebih baik dari ECD tetap; persistence 0,124 / 0,350). Tanpa respons cutting: MAE 12-1/4" 0,123 tetapi ECD-maks 6 jam memburuk (0,298) → respons cutting perlu dikalibrasi ulang per lubang.
- [x] **Balasan klien & data 24 Nov (malam):** zip "Model Training ECD-20261124…" diekstrak ke `data/Model Training ECD/_ekstrak_zip_20261124/` (asli tidak disentuh). Isi rekaman LAS/CSV identik dengan yang sudah masuk (md5); yang baru: 12 mud report (BEKA-253 ×7, BEKA-254 ×5) + MW Rec 04 BDSI 60 versi 22 Nov (sampai 4.361,5 ft, sudah di-upload, 7.724 baris). GW339 tidak ada di zip (klien taruh di GDrive).
  - MW BEKA-254 0 & 545 ft 10,0 → 8,7 (salah ketik, konfirmasi klien). 12-1/4" 2.962–3.723 ft = 10,2 terkonfirmasi mud report. Celah 545–2.962 ft: ECD 10,0–10,6 → MW naik bertahap, mud report 28–31 Jul belum ada → BEKA-254 belum ikut training.
  - MW BEKA-253 diganti 21 titik densitas terukur mud report (Sheet2 lebih rendah 0,2–0,4 ppg di 12-1/4").
  - PV/YP section BEKA-253/254 = median mud report (12-1/4" KCl Polyamine PV 21/29, YP 29/33; 8-1/2" RDIF PV 17/14, YP 30/29).
  - Ukuran casing (klien): 17-1/2"→13-3/8", 12-1/4"→9-5/8", 8-1/2"→7", 6-1/8"→4-1/2"; ID default dari WSDP (13-3/8" 54,5#, 9-5/8" 36#, 7" 26#).
  - WSDP GW339 (P_BLSE27_0003HW_MSF) & GULA25_0001 (sumur berikut rig BDSI 61, ±2 minggu) tersimpan; GW339: 12-1/4" CP 630, 8-1/2" LP 5.651 (7" di 5.354), 6-1/8" lateral TD 7.142 ftMD; ECD harus < 11,43 di Menggala, < 12,38 di lateral.
  - Section GW339 diisi; kolom baru `since` (berlaku sejak waktu) untuk casing yang di-set lebih dangkal dari TD section.
  - `hole_reached_robust`: reset bila hole depth bertahan > 150 ft lebih rendah ≥ 2 jam dan stabil (≤ 150 ft/30 mnt); angka < 10 ft diabaikan. Memperbaiki glitch: GW339 9.909→5.357 (16 Nov) & 1.054→630, BEKA-255 4.470→3.061 (TD sebenarnya 4.139 = sheet 4.141), BEKA-253 4.704→4.321 (= mud report 4.320), BDSI 18 3.559→3.195, BDSI 60 524→287.
- [x] **GW339 rathole (klien 27 Nov):** 12–24 Nov tidak ada penambahan kedalaman; 7" di-set lebih awal di 5.354 (DDR 12 Nov: wash down tanpa kemajuan, "spiked pressure"). Section: 5.354 since 13 Nov = lubang 8-1/2" + string 6-1/8" (ID 7" 6,276), 5.651 since 13 Nov = 6-1/8". Baris `since` kini butuh waktu DAN kedalaman. Tanpa PWD di 6-1/8" → validasi 12–24 Nov lewat kejadian spike SPP/pack-off yang di-highlight klien, bukan ECD.
- [ ] **GW339 (sumur uji):** ECD terukur hanya sampai 10 Nov; sejak 11 Nov (lateral) tidak ada ECD, MW Rec 04 hanya sampai 5.650 ft (lumpur 8-1/2" 10,3; lateral 8,7–9,3 tidak tercatat → isi MW di rencana ramalan). 14–16 Nov hole naik ke 9.909 lalu kembali ke 5.357: tanya klien (sidetrack/re-entry?). Butuh dari GDrive: Rec 01/02/04/07 terbaru termasuk 2 hari tambahan, PWD lateral bila ada.
- [ ] **PDSI 53.2:** detektor menangkap urutan prekursor (tag berulang −6,5 jam, pack-off −2,4 jam, overpull 212 vs 119 klbs −22 mnt) tetapi semua ADVISORY, tidak pernah naik ke WARNING → pertimbangkan eskalasi bila prekursor berulang/beruntun. Belum ada ECD, survey, MW Rec 04, DDR stuck.
- [x] **Data baru klien 27 Nov (`data/data_baru_11-27-2026`, 150 zip + 12 PDF + sheet):** diekstrak ke `data/_ekstrak_data_baru_20261127/` (asli tidak disentuh). sha256 vs DB: sumur lama (BDSI 18/19/21/60/61, MANGGA=ACS26) identik; file tambahan sumur lama (Rec 03 time, BDSI 61 Rec 02 10–16 Nov, MANGGA Rec 02 11–14 Nov) kosong. 12 mud report = sama dengan 24 Nov. Sheet: + 4 sumur, BEKA "Update".
  - Sumur baru: **BLSE-055** (P_BLSE26_0002HW, ACS-26), **MINAS-2212** (P_MINA26_0013HW, BDSI-19), **MINAS-2211** (P_MINA26_0014HW, BDSI-19) = train; **BLSO-717** (GW-336, sedang dibor, s.d. 27 Nov 02:54) = blind. Section dari sheet (cocok dengan titik ganti lumpur Rec 04).
  - BEKA-253/254/255: set Navita lengkap (Rec 01/02/03/04/07). Template lama identik (selisih 0) → append. Survey & PPFG draft pertama. MW: BEKA-253 = Rec 04 150–2.212 + mud report; BEKA-254 = Rec 04 545–2.293 (celah 545–2.962 terisi: naik 9,2 → 10,2; ekor 8,7 di 2.294 dibuang) + titik kurasi; BEKA-255 = Rec 04.
  - BEKA-255 TD = 4.144 (rekaman). Sheet "Update" 4.470 = glitch 30 Sep (hole & bit naik 3.061 → 4.470 dengan pompa mati).
  - Parser: torque `lbf.ft` → kft·lb (5 file Rec 01 BLSE-055). Alias dirapikan (WID nama rig/angka dibuang).
  - `hole_reached_robust(bit=, flow=)`: kedalaman baru (> puncak) hanya bila bit ≤ 50 ft dari dasar & flow ≥ 50 gpm. MW = as-of hole tercapai − 10 ft (`MW_LAG_FT`; label ECD−MW mustahil 4.613 → 3.390).
  - Model **v3** (id 7, candidate, RF, 11 sumur train, 66.240 baris): blind MAE BDSI 60 0,294 · GW339 0,272 · BLSO-717 0,356 (v1 0,555 / 0,366 / 0,329). LOWO 0,285 (CI 0,24–0,34); BDSI 61 LOWO 0,312 (v2 tanpa margin MW 0,214) karena 24–25 Okt MW di TD 17-1/2" ambigu → minta mud report BDSI 61 23–28 Okt. **Klien 27 Nov: Rec 04 sudah sesuai** — MW dinaikkan bertahap sepanjang 12-1/4" (10,0 di 1.535 → 11,5 di CP 3.805, permainan window margin), diturunkan di awal 8-1/2" (9,8 di 3.810). Jadi 10,0 berlaku mulai bor 12-1/4" (28 Okt), bukan saat casing 24–25 Okt → mendukung margin 10 ft (v3). Selisih ECD−MW ±1,1 ppg di 17-1/2" BDSI 61 dianggap nyata (cutting top hole), bukan salah MW. v2 (id 6) = varian tanpa margin MW. **v3 dipromosikan ke shadow 27 Nov (permintaan user); v1 diarsipkan (artifact tetap ada untuk rollback).**
- [ ] Berikutnya: (a) PV/YP spek dari klien lalu ulang uji mundur (C/G), terutama 12-1/4" (0,192 dengan PV/YP contoh) (BDSI 61, ACS26, BDSI 18/19/21, BEKA) lalu ulang uji mundur 5 sumur dengan hidraulika; (b) ganti section bila rencana melewati batas section (sekarang: section di jam mulai untuk seluruh rencana); (c) surge saat pompa hidup & swab/surge saat trip (butuh data ECD tidak beku / memory PWD); (d) bending memakai data section yang sama (`docs/BENDING_INTEGRATION.md`).
- [ ] Belum ada PPFG **approved** di sumur mana pun (semua draft) → margin di Live Monitor & ramalan resmi kosong sampai Geomechanics approve.
- [ ] Konfirmasi katalog dari klien (ukuran DP/HWDP/DC rig, jumlah DC/HWDP per section, casing/liner + connection, datasheet batas bending sambungan) → lalu bangun tabel/API/UI sesuai `docs/BENDING_INTEGRATION.md` §8.

### 0.0000 Estimasi bending moment (permintaan klien 22 Nov 2026) — script v1, belum masuk aplikasi

- Konteks: laporan SLB NFQ24-04 hal. 5 (`BND_MAX_DMM` / `BND_AVG_DMM`) = sensor downhole di BHA, dibaca dari memori (MADPASS). Tidak bisa dari Rec 01; data PHR tidak punya channel bending; vibrasi Rec 02 hampir kosong (BDSI 18 STICKSLIP 178/5.129 baris, MANGGA VIBLAT semua 0).
- Disepakati klien: buat **estimasi** sebagai tambahan analisa. Script `tools/bending/` (bending = E·I·κ dari survey Rec 07, side force soft-string Johancsik dengan FF + berat block dikalibrasi ke hookload PU/SO terukur, channel per 30 s → CSV + LAS).
- Uji (string contoh): BDSI 18 DLS maks 7,5°/100 ft → bending BHA 27,4 kft·lbf; kalibrasi FF 0,30, block 27,4 klb, PU cocok (median 1,3 klb), SO horizontal meleset ±20 klb.
- Butuh dari klien: BHA report / string design per run, shoe MD, event stuck berlabel (untuk ambang).
- 22 Nov (lanjutan): klien — OD tool joint DP ±6-5/8", hole size boleh di-update manual, lubang dianggap slick; minta entry manual seperti MW Rec 04 (belum dibuat: usulan form "String & Lubang" di Edit sumur, atau record manual Navita). Ditambah template casing/liner + cek batas bending sambungan (`bend_limit_dls` / `bend_limit_ksi`, channel `BEND_UTIL_MAX`, `bending_limits.csv`); uji run casing 7" GW339 11–12 Nov (ppf & batas = asumsi).
- Bila hasil dengan BHA asli meyakinkan: jadikan channel di Analisis Anomali / Live Monitor (perlu input BHA per run di aplikasi).

### 0.000 Audit analisis & ML (22 Nov 2026)

- **Bug diperbaiki:** MW (effective-from hole depth) memakai `cummax()` polos → satu spike hole depth mengunci MW terlalu tinggi.
  GW339: spike 635→3634 ft (29 Okt, sesudah data kosong 22,6 jam) membuat MW 10.0 (seharusnya 8.9/9.7) pada 8.521 baris / 760 titik berlabel.
  Diganti `hole_reached_robust()` (kenaikan ≤ 200 ft + 1000 ft/jam × jeda, maks ±300 ft; lebih besar butuh 10 sampel konfirmasi). Test: `tests/test_hole_reached.py`.
  Sumur training tidak terdampak (0 titik berlabel berubah) → model ecd-rf v1 tidak perlu dilatih ulang.
- Angka blind GW339 dengan MW benar: MAE 0,364 / bias −0,206 / cakupan interval 66% (catatan model tersimpan masih 0,337 sampai training ulang berikutnya).
- Tidak ada look-ahead di detektor; ECD terukur tidak dipakai sebagai fitur; LOWO grouped per sumur; prediksi 100% saat pompa hidup, 0 saat pompa mati.
- Tetap terbuka: interval terlalu sempit di sumur blind (31–66% vs target 90%); bias BDSI 60; MW BEKA-253/254/255 belum ada; hole depth GW339 14–16 Nov naik ke 9909 ft (kemungkinan glitch tracking depth, tidak memengaruhi MW).

## 0.00 Studi Kasus Rathole GW339 (usulan klien 22 Nov 2026) — DONE v1
- Sumber: DDR GW-339 #38 (11 Nov) & #39 (12 Nov Rev 1). Casing 7" di-set lebih awal di 5354 ftMD (tag 5330–5351 saat RIH), TD 8-1/2" 5651 → rathole ±297 ft; CIP 12 Nov 19:30 WIB. 6 event dari DDR dicatat (status Draft → perlu dikonfirmasi Drilling Eng).
- Fitur: field `rathole` per sumur (Data & Upload → Edit sumur), tanda zona di setiap indikasi (Live Monitor / Analisis Anomali), arsir rathole di Profil Depth, halaman **K · Studi Kasus Rathole** (fase 1 validasi ECD ⓥ vs APWD, fase 2 tren harian di zona rathole), jenis laporan `rathole` (Excel 6 sheet).
- Hasil awal: fase 1 (GW339 blind) MAE 0.337 ppg, bias −0.16; di kedalaman rathole bias −0.44 (ECD−MW naik ke ±1.1 ppg). Fase 2: SPP/100 gpm 391→498→550→743 (17–20 Nov), 16/17 torque spike & 27/47 pack-off di zona rathole; ECD ⓥ datar ±10.95 → model belum menangkap efek lubang 6-1/8"/restriksi.
- Perlu dari klien: DDR 13–20 Nov, MW aktual (DDR 10.4 vs Rec 04 10.3), approval PPFG GW339, data run 6-1/8" ber-PWD sumur lain (agar ukuran lubang bisa jadi fitur model).
- Backlog: parser otomatis PDF DDR (time log → event), fitur ukuran lubang di model.

### 0.0 Retraining 22 Nov 2026 (data `data/Model Training ECD`, data lama dihapus; backup `backups/20261122_073117`)
- Re-import 10 sumur dari folder (read-only). `MANGGA 0004` = ACS26 (header `ACS-26/MANGGA-04`); **BDSI 60 = sumur BEKA-256 di rig BDSI-60**, sumur blind tetap. GW339 & PDSI 53.2 (studi kasus) dipertahankan. BEKA: hanya LAS (CSV template = data sama).
- Model `ecd v1` RF (id 5, candidate), dipilih dari LOWO. Train berlabel: ACS26, BDSI 18/19/21/61. Blind: BDSI 60 + GW339.

| Model | MAE LOWO | Blind GW339 | Blind BDSI 60 |
|---|---|---|---|
| MW-only (a+b·MW) | 0.289 | 0.429 | 0.588 |
| **RF (dipakai)** | **0.236** | **0.337** | **0.538** |
| XGB | 0.345 | 0.317 | 0.586 |
| LGBM | 0.269 | 0.308 | 0.535 |

- BDSI 60: ΔECD (ECD−MW) terukur hanya +0.12 ppg (sumur training ±0.6) → semua model over-predict ±0.5 ppg; 19 Nov ECD median < MW (−0.24) → **tanya klien** (MW Rec 04 vs MW aktual / kalibrasi tool).
- Cakupan interval 90% di sumur blind baru 69% (GW339) & 31% (BDSI 60) → interval dari residual LOWO terlalu sempit untuk sumur baru; perlu lebih banyak sumur berlabel sebelum shadow.
- Masih tanpa prediksi (UNAVAILABLE): BEKA-253/254/255 (belum ada Rec 04 MW; BEKA-254 punya 19 rb titik ECD yang belum terpakai), GW336 (file time kosong).

## 1. Roadmap Bergerbang [PHR Bab 10] — ringkas

| Fase | Aktivitas | Gate | Deliverables [PHR 10.1] | Waktu (usulan) |
|---|---|---|---|---|
| **0 Scoping** | owner, akses data, daftar sumur, KPI, use case, persetujuan dokumen | ☐ Scope approved | dokumen desain disetujui, daftar keputusan [PHR 12.2] | Nov 2026 (sekarang) |
| **1 Data readiness** | record mapping, QC, time–depth alignment | ☐ Data QC sign-off | source-to-target mapping, data dictionary, QC report, readiness matrix, missingness map | akhir Nov |
| **2 Offline modeling** | baselines, RF/XGB/LGBM, blind-well, margin PPFG, studi kasus offline | ☐ Model performance reviewed | EDA report, model registry, validation pack, laporan studi kasus | akhir Nov – awal Des |
| **3 Shadow mode** | inferensi live tanpa tindakan (GW339, GW337) | ☐ Alarm/latency/quality acceptable | dashboard config, event taxonomy, log alarm/latency, feedback | awal Des (setelah gate 2) |
| **4 Controlled pilot** | alert dibantu RTO engineer | ☐ Pilot review & HSE approval | SOP/response guide, pilot report | menyusul |
| **5 Scale-up** | lebih banyak rig/section, drift, governance | ☐ Production change approval | handover package | menyusul |

**Prinsip yang mengikat semua fase:**
1. **Produk utama = nowcast ECD.** Forecast 5–15 mnt adalah fase terpisah [PHR 5.1].
2. **Surface-only input contract.** ECD/ANP/PWD hanya target [PHR 4.1, 7.3].
3. **PPFG layer terpisah & berversi (approved)**, tidak dicampur dengan label. Perubahan PPFG **bukan** pemicu retraining [PHR 4.2A, 7.4].
4. **No look-ahead leakage** [PHR 5.4]. Mode cut-off memakai aturan yang sama.
5. **Grouped per sumur + blind-well.** Tidak ada random split per baris [PHR 2.5, 5.7].
6. **Advisory tool.** Output membawa model version, completeness, quality, dan versi PPFG. Saat input invalid → *unavailable/low confidence* [PHR 4.6].
7. **Stuck pipe = engine terpisah (H4).** Dimulai dari rules + anomaly scoring offline, lalu shadow [PHR 8.3, 12.3].

---

## 2. Temuan dari Data, Dokumen & Chat Klien

### 2.1 Data source register [PHR 5.3]
| Rec | Isi | Basis | Status |
|---|---|---|---|
| 01 IDS Rig | depth, block, ROP, hookload, WOB, torque, RPM, SPP, flow in, flow out %, pit, gain/loss, SPM | Time & Depth | ✅ 9 + 2 sumur |
| 02 MWD/PWD | ECD, ANP, TVD, mud density, temperatur, inc/azi kontinu | Time & Depth | ✅ (tanpa ECD di GW337, PDSI 53.2, GW339 6-1/8") |
| 03 PPFG | PP, SFG, FG Min/Max, SHMax, OBG, Formation | Depth | ✅ (perlu status approved) |
| 04 Mud Weight | MUDWEIGHT, REMARK | Depth | ✅ (aturan effective-from perlu disetujui) |
| 07 Survey | MD, TVD, inc, azi, DLS | Depth | ✅ (kecuali Gula010, PDSI 53.2) |
| 08 LWD | ECD, caliper (BDSI 18/19) | Time & Depth | **opsional**, di luar 5 record proposal |
| 05, 06 | — | — | tidak diasumsikan ada |

### 2.2 Inventaris data di folder
| Folder / file | Sumur | Isi | Catatan |
|---|---|---|---|
| `Model Training ECD/bdsi 61 Gula0010` | BDSI-61 / GULAMO010 | Rec 01, 02, 03, 04 | Rec 01 time ±300 MB/minggu |
| `…/BDSI 18 MINA26 0017 HZ (5D-83A)` | BDSI-18 | Rec 01, 02, 03, 04, 07, (08) | horizontal |
| `…/BDSI 19 MINA 02222 HZ (3D-49D)` | BDSI-19 | Rec 01, 02, 03, 04, 07, (08) | horizontal |
| `…/BDSI 21 MINAS 2218 (6D-95A)` | BDSI-21 | Rec 01, 02, 03, 04, 07 | |
| `…/GW336 MUTI25 001 OPT` | GW336 | Rec 01, 02, 03, 04, 07 | 10–26 Okt |
| `…/MANGGA 0004 (O-O-44 A)` | ACS26 | Rec 01, 02, 03, 04, 07 | usulan blind tetap |
| `…/BEKA-253, 254, 255` | BEKA | template gabungan Rec 01 + ECD, 12.25" & 8.5" | Jun–Okt 2026 |
| `Sumur Uji Berjalan/GW339 BLSE0056` | GW339 | Rec 01, 02, 03, 04, 07 | studi kasus present |
| `export_las_record_01/02_21-11-2026_*.LAS` (root) | GW-339 / BLSE-056 | Rec 01 & 02 tanggal 20 Nov | **ECD kosong**; usul dipindah ke folder GW339 (menunggu konfirmasi) |
| `Sumur Uji Berjalan/PDSI 53.2` | BLSE-57 | 1 LAS + 1 CSV (~1 mnt) | **tanpa ECD**; kasus stuck |
| `12.25in section`, `8.5in Section` | Gula010 (export lama) | custom 20 channel | digantikan full record |

### 2.3 Temuan QC (detail di desain Bab 6.2 & `CHANNELS.md` §8–10)
- [x] ~~MW kosong di Rec 02~~ → MW dari **Rec 04**.
- [x] ~~TVA/GL/MFOP tidak ada~~ → ada di full Record 01.
- [x] ~~Tabel FG belum ada~~ → **Rec 03**. Kolom `FORMATION` Gula010 kosong → perlu formation tops.
- [ ] Outlier ECD 0,98–157 ppg → flag + review log, tidak dibuang otomatis [PHR 6.2].
- [ ] `Date/Time` rig vs `dtsrv` ±7 jam → normalisasi UTC, tampil WIB.
- [ ] Depth `.m` = ft; null `-999.25`; `WID` salah (`Kopar-52`, `P_BLSE27_0003HW_MSF`).
- [ ] PDSI 53.2: mnemonic berbeda, ±1 mnt, ECD = 0, TVD = 0 → alias + TVD survey.
- [ ] GW339 20 Nov: sampling 1–14 dtk, gap 04:17–06:01, `ACTC` = 0, tank bernama rig, 2 `SPARE`, SPP/WOB negatif di Rec 02.

### 2.4 Proposal PHR → keputusan yang mengikat (ringkas)
| Bagian | Keputusan |
|---|---|
| 1.2, 5.3 | lima record inti; Rec 08 opsional |
| 2.2, 8.1 | margin di bit **dan** open-hole exposed interval, dengan uncertainty; FG approved |
| 2.4, 5.1 | label = ECD PWD terukur lolos QC; tidak pernah dari hydraulic baseline |
| 4.2 | Layer A–E; raw tables + time table + depth table; as-of join |
| 4.3, 9.2 | enam dashboard + kontrol production |
| 4.4 | PHR-H1..H4 (GW339: GW-H1..H4) |
| 4.5, 5.7 | lima tahap validasi; metrik MAE/RMSE/R²/P90/P95/bias/kalibrasi; CI grouped bootstrap |
| 5.5 | baseline wajib MW-only, hidraulik, persistence; hybrid residual |
| 6.3 | sinkronisasi 7 langkah; measurement/transmission/ingestion time |
| 7.1 | eksperimen A–F; laporan per section 12.25"/8.5" |
| 7.4 | promotion gate; retrain karena drift/mud/section, bukan karena PPFG |
| 8.4 | Advisory/Warning/Critical; rekomendasi verifikasi; tanpa perintah otomatis |
| 10.2 | tujuh peran + approval |

### 2.5 Masukan klien (chat) → keputusan (semua sesuai proposal, lihat desain Lampiran F.2)
- [x] Sloughing: pumps off → MW statis vs batas bawah; pumps on → mekanis (torque/drag/SPP).
- [x] "Pre-drill" diganti evaluasi MW (istilah klien "MWW") → Profil Depth. Output berupa **rekomendasi verifikasi**.
- [x] FG Min dari model reservoir saat drilling → Rec 03 berversi + approval.
- [x] Tampilan ala template Navita (multi-channel satu sumbu, skala bisa diatur, picker), log format + kolom ALERT.
- [x] Flow out, tank volume, gain/loss → loss/influx warning [PHR 8.2].
- [x] Analisis mundur dengan cut-off tanpa menghapus file → no look-ahead.
- [x] Output "sejak jam berapa" → risk score + onset per indikator (modul H4).
- [x] Laporan + presentasi dibantu AI → halaman Laporan (AI eksternal disetujui 21 Nov).
- [x] Room tidak dibatasi → Overview.
- [x] Ekspektasi "≈100 %" → blind-well dijelaskan.
- [x] Login akun lokal (21 Nov).

---

## 3. Fase 1 — Data Readiness (K1) · gate: Data QC sign-off

### 3.1 Setup
- [ ] Struktur proyek:
  ```
  ecd/
  ├── data/raw/              # zip asli Navita (read-only)
  ├── data/processed/        # parquet per sumur/record
  ├── config/mnemonics.yaml  # data dictionary + alias (CHANNELS.md §0, §9)
  ├── services/{etl,ml,anomaly,api,dashboard,report}/
  ├── notebooks/             # EDA & studi kasus
  ├── docker-compose.yml · Makefile · .env
  ```
- [ ] Service: `db` (PostgreSQL + TimescaleDB + Parquet), `etl`, `ml`, `anomaly`, `mlflow`, `api`, `dashboard`, `report`, `jupyter`.

### 3.2 Layer A — Data acquisition [PHR 4.2]
- [ ] Ingest **zip** → LAS (lasio, streaming) & CSV; deteksi record (header + nama file) & basis time/depth.
- [ ] **Raw tables per record** disimpan apa adanya, dengan provenance (file, waktu ingest, source timestamp, depth reference).
- [ ] Rec 05/06/08 disimpan mentah. Rec 08 hanya dipakai bila disetujui.
- [ ] Upload inkremental (dedup overlap), folder dipantau.

### 3.3 Layer B — Data assurance [PHR 4.2, 6.1–6.3]
- [ ] **Data dictionary** di `config/mnemonics.yaml`: canonical name, original tag, unit, sensor origin, sampling, time zone, missing convention, range, valid section, owner.
- [ ] Mapping eksplisit (tanpa tebak nama); alias Navita / BEKA / PDSI 53.2 / tank GW339.
- [ ] QC berlapis: schema, unit, duplicate, frozen sensor, impossible jump, gap, drift, outlier fisik, cross-sensor. Clipping di-fit pada training saja.
- [ ] Sinkronisasi 7 langkah [PHR 6.3]: ID & unit → event time UTC → bit/hole depth & TVD survey → clock offset rig–MWD (cross-corr) → as-of join ±15 dtk → mapping Rec 03/04/07 per depth & versi → audit mismatch.
- [ ] Bedakan measurement / transmission / ingestion time.
- [ ] Resample ke grid tetap. Gap diberi flag, tidak diinterpolasi melewati batas.
- [ ] **Operating state**: drilling rotary, sliding, reaming, sirkulasi, connection, TIH, TOH, pumps off (dari `ACTC` bila terisi, atau dari aturan).
- [ ] Tabel kanonik: (a) time-indexed operational features, (b) depth-indexed well context.
- [ ] **Target availability** per sumur/section (coverage label ECD).

### 3.4 Layer D (awal) — PPFG & MW berversi
- [ ] `ppfg(well, md, tvd, pp, sfg, fg_min, fg_max, shmax, obg, formation, version, effective_date, approver, applicability, tvd_datum, uncertainty, status)`.
- [ ] `mud_weight(well, md, mw, remark, effective_from_rule, version)`. Aturan effective-from disetujui Mud Eng.
- [ ] Alur approval: draft → approved (Geomechanics).

### 3.5 Katalog event [PHR 4.5A]
- [ ] Skema: timestamp onset, MD, mode operasi, kategori (loss, influx, pack-off, tight hole/sloughing, differential, mechanical, stuck, noise), confidence, sumber (DDR/laporan/RTO), status review.
- [ ] Isi awal: PDSI 53.2 (dari PPTX). GW339 & 9 sumur training menunggu DDR.

### 3.6 Deliverables Fase 1
- [ ] Source-to-target mapping · data dictionary · QC report per sumur · data readiness matrix · missingness map · outlier review log · lineage diagram · **sign-off RTO**.

---

## 4. Fase 2 — Offline Modeling (K2, K3, K4 offline) · gate: Model performance reviewed

### 4.1 EDA [PHR 6.4]
- [ ] Per section & state: ECD–flow/SPP/MW/ROP/RPM; ECD vs TVD/MD + PPFG envelope + shoe + mud changes; lag/hysteresis.
- [ ] Bandingkan area (Beka, Minas, Gulamo, Balam) → perlu model per cluster?

### 4.2 Model ECD (nowcast) [PHR 5.5–5.7, 7.1–7.3]
- [ ] Fitur sesuai [PHR 5.5]; lag hanya dari masa lalu; konfigurasi **surface-only** & *sensor-enhanced* dilaporkan terpisah.
- [ ] **Eksperimen A** baseline: MW-only, persistence, hidraulik (butuh reologi/geometri; bila belum ada, tandai).
- [ ] **B** RF · **C** XGBoost · **D** LightGBM · **E** LSTM (bila time series stabil) · **F** hybrid residual.
- [ ] Grouped CV per sumur. Scaler/imputasi/feature selection di-fit per fold training. Satu sumur **blind tetap** (usulan ACS26).
- [ ] Uji ekstrapolasi **12.25" → 8.5"** [PHR 4.4].
- [ ] Metrik: MAE, RMSE, R², P90/P95, bias, kalibrasi, % dalam toleransi. Hasil per well/section/formasi/state. CI dari grouped bootstrap.
- [ ] Grafik wajib: actual vs predicted, residual by depth/flow/section, distribusi error, kalibrasi, SHAP.
- [ ] Uncertainty/prediction interval (dari residual blind per state) + detektor OOD.
- [ ] Evaluation report per sumur (desain Appendix B).
- [ ] Registry MLflow (versi data, code, hyperparams). Status Candidate → Shadow → Production.

### 4.3 Pressure window & loss/influx (K3) [PHR 8.1–8.2]
- [ ] Margin atas di bit & open-hole exposed interval (shoe → bit), margin bawah, margin statis. Ketidakpastian ditampilkan sebagai interval.
- [ ] Rule loss/influx: margin + pit + flow out−in + SPP. Nonaktif bila channel tidak ada.
- [ ] Backtest alert pada sumur historis: jumlah alert per tingkat, false alert per rig-day.

### 4.4 Modul stuck-pipe offline (K4) [PHR 8.3, 4.5A]
- [ ] Baseline per depth/state (P/U, S/O, RO, torque, SPP vs flow).
- [ ] 🆕 **Detektor lonjakan ECD ⓥ** untuk run tanpa PWD (PDSI 53.2 BHA #4): jalankan ECD ⓥ sepanjang run, tetapkan ambang x ppg / y mnt dari fluktuasi normal ECD ⓥ di sumur training, aturan abaikan (pompa baru hidup, connection, perubahan flow/MW); bandingkan dengan kronologi report PHR → lead time.
- [ ] 🆕 Minta **report stuck pipe PDSI 53.2 yang sudah dirilis PHR** (ground truth H4).
- [ ] Detektor rules + statistik (z-score robust, EWMA/CUSUM, hysteresis, durasi minimum): tag berulang, overpull, torque spike/stall, pack-off, residual ECD, differential (pipa diam), MW statis < batas bawah.
- [ ] Risk score 0–100 + onset per indikator + kategori dugaan (pack-off / differential / mechanical dievaluasi terpisah).
- [ ] **Mode cut-off** + uji otomatis: hasil tidak berubah bila data > T dihapus.
- [ ] **Studi kasus PDSI 53.2** (P3) & **GW339** (P4). Metrik: lead time vs onset terverifikasi, recall, precision, false alarm/hari.

### 4.5 Laporan studi kasus (P6)
- [ ] PDF/PPTX dengan narasi AI dari ringkasan hasil, catatan hipotesis, dan konfirmasi klien/koordinator.

---

## 5. Fase 2 → 3 — Dashboard & API (Layer E, Lapisan 5)

Sesuai [`UI_MOCKUP.md`](UI_MOCKUP.md):
- [ ] **Login akun lokal** (hash password, peran [PHR 10.2], akses per room) + audit log.
- [ ] **Overview** multi-room tanpa batas.
- [ ] **1 Live Monitor**: header atribut wajib (freshness, latency, state, model version, completeness, PPFG version), last valid vs current, degraded mode, track multi-channel ala Navita (skala per channel, preset, kunci ppg), Picker/Realtime/Latest Scroll/Show All, log format + ALERT, panel pressure window, alert card + ack.
- [ ] **2 Profil Depth**: MD/TVD, PPFG berversi, shoe/section, exposure interval, uncertainty, mode Rencana MW.
- [ ] **3 Riwayat Event**: kategori, label confidence, review workflow, evidence, audit.
- [ ] **4 Data & Upload**: kelengkapan 5 record, target availability, schema QC, clock drift, lineage, sign-off.
- [ ] **5 Formasi & FG**: versi, effective date, approver, applicability, datum, uncertainty, approve.
- [ ] **6 Model ML**: dataset & split, hasil blind per eksperimen, SHAP, promotion gate, rollback, lineage, drift.
- [ ] **Analisis Anomali** (modul H4): cut-off, baseline, risk score, indikator, verifikasi, lead time.
- [ ] **Laporan** (AI eksternal: kunci API di `.env`, bisa dimatikan, hanya ringkasan hasil dikirim).
- [ ] **Pengaturan**: ambang berversi + approval Drilling Eng & HSE, preset, user, AI, WIB.
- [ ] API: `/ingest`, `/wells`, `/timeseries`, `/predict`, `/ppfg` (+approve), `/mudweight`, `/anomaly/run?cutoff=`, `/events` (+review), `/backtest`, `/models/{id}/promote|rollback`, `/report`, `/audit`.
- [ ] Downsampling min/max per bucket; gap tidak disambung.

---

## 6. Fase 3 — Shadow Mode · gate: Alarm/latency/quality acceptable
- [ ] Live inference **tanpa tindakan operasional** di GW339, GW337 (awal Des, setelah gate Fase 2).
- [ ] Catat: latency source-to-display, data availability, alert per tingkat, false alert per rig-day, feedback engineer, adoption (ack/review).
- [ ] Monitoring error (bila ada label) & drift.
- [ ] Event taxonomy final + dashboard configuration.

## 7. Fase 4 — Controlled Pilot · gate: Pilot review & HSE approval
- [ ] Alert dibantu RTO engineer; SOP/response guide.
- [ ] Evaluasi kelayakan early warning stuck (K5): lead time & beban false alarm layak bagi RTO? [PHR 12.3]
- [ ] Pilot report: error per operating state, alert quality, data latency, feedback engineer [PHR 1.5].
- [ ] Evaluasi nilai ekonomi skenario [PHR 11.2].

## 8. Fase 5 — Scale-up · gate: Production change approval
- [ ] Lebih banyak rig/section; retraining dipicu drift / mud system / section / performa turun.
- [ ] Governance: versioning, approval, audit, rollback plan, model performance review [PHR 5.8].
- [ ] Handover package: manual pengguna (tanpa Python), manual instalasi Docker, runbook retraining.

## 9. Testing & Dokumentasi (berjalan di semua fase)
- [ ] Unit test ETL (LAS/CSV/zip, alias, null, satuan, timezone), test API, **test no look-ahead / cut-off**, test promotion gate.
- [ ] README: `docker compose up`, upload zip, tambah sumur, approve PPFG.

## 10. Backlog di luar proposal (hanya bila disetujui — desain Lampiran H C6)
- [ ] What-if (flow/RPM/ROP/MW → ECD).
- [ ] Proyeksi ECD per depth / forecast 5–15 mnt (fase terpisah setelah uji prospektif [PHR 5.1]).
- [ ] Citra cutting (SOP foto, label, CNN).
- [ ] Notifikasi WhatsApp/Telegram.

---

## 11. Yang Perlu Dikonfirmasi / Dikirim Klien

Daftar lengkap dengan usulan default ada di **desain Lampiran H**. Yang paling menentukan:
- [ ] **A14 Baseline hidraulik PHR** + reologi PV/YP, hole/casing size, BHA (baseline wajib [PHR 5.5, 12.2]).
- [ ] **A17 Provenance label ECD Rec 02** (PWD, kedalaman sensor, kalibrasi) + **A16** interval PWD per sumur.
- [ ] **A13** Rec 08 dipakai (opsional) atau tidak.
- [ ] **A10/A11** katalog event: DDR kejadian di 9 sumur training & GW339; waktu efektif MW 10,4 → 10,0.
- [ ] **A1** MW di Rec 04 · **A2** arti ACTC · **A3** formation tops · **A4–A7** pertanyaan file GW339 20 Nov · **A8** data Navita PDSI 53.2.
- [ ] **B6** tingkat alert Normal/Advisory/Warning/Critical · **B1/B12** batas bawah & margin open hole · **B11** horizon forecast · **B14** aturan effective-from MW.
- [ ] **E2/E5** target akurasi & engineering tolerance (ditetapkan PHR setelah studi data).
- [ ] **F7** nama approver tiap peran · **A15** persetujuan data owner · **G3** penyetuju dokumen.
- [ ] 🆕 **A18/A19 Clean-out run:** apakah PWD sumur training merekam saat clean-out/reaming/back-reaming; daftar run BHA tanpa ECD tool berikutnya.
- [ ] 🆕 **Audit label per state clean-out** (Fase 1): hitung jam ECD valid di sirkulasi/reaming/back-reaming/washing per sumur → menentukan apakah ECD ⓥ boleh dipakai di clean-out (desain Bab 5.1, 5.7).
- [ ] 🆕 **Data BDSI 60** (sedang di-download klien) → audit & QC → tetapkan peran: **blind tetap (usulan)** atau sumur training ke-10 (E3).
- [x] ~~Pemetaan hipotesis~~ → H4 di PDSI 53.2 (statis), H1–H3 di GW339 (dinamis, shadow) + blind-well; disepakati klien 21 Nov (desain Bab 4.4).
- [x] ~~F3 Login~~ → **akun lokal** (21 Nov).
- [x] ~~F2 AI eksternal~~ → **boleh**; hanya ringkasan hasil yang dikirim (21 Nov).
- [ ] Opsional: pindahkan 2 file LAS 20 Nov ke `Sumur Uji Berjalan/GW339 BLSE0056` (menunggu persetujuan).
- [x] 🆕 **27 Nov — bug "saat loss ECD di bawah MW"** (klien): prediksi ECD ⓥ v3 sempat < MW di 0,4–14 % baris pompa hidup. Perbaikan: Δ = ECD − MW dipotong ≥ 0; label ECD terukur < MW − 0,05 tidak dipakai training (2.496 baris); loss + ECD terukur < MW − 0,1 → WARNING. Kandidat v5 (id 9) dilatih ulang, **belum dipromosikan**.
- [x] 🆕 **27 Nov — GW339 9.909 ft = shifting** (konfirmasi klien): lompatan depth tanpa jeda data yang mustahil dibor kini ditolak. Ikut memperbaiki glitch BEKA-255 30 Sep (4.470 ft, pompa hidup).
- [ ] 🆕 **GW339 20–27 Nov** time-based di Google Drive klien → unduh ke `data/inbox/GW339/`. Klien 27 Nov: 8-1/2" landing 5.651 ft (sebelumnya salah ketik 12-1/4"; section sistem sudah 8-1/2").
- [x] 🆕 **Loss tanpa PWD** (27 Nov): episode loss diberi catatan "ECD ⓥ asumsi kolom penuh, tekanan nyata bisa lebih rendah, cek margin ke PP" + overbalance statis MW − PP (bila PPFG approved); dengan PWD & ECD < MW: margin ECD terukur ke PP. Tampil di Live Monitor, Analisis Anomali, alasan alert, Panduan.
- [ ] Detektor loss BDSI 61: 1.353 episode (terlalu bising?) → audit ambang flow out/pit.
- [x] 🆕 **27 Nov — Laporan harian/event: tabel "Jam per state operasi"** (pertanyaan klien): aturan state, jam berbobot durasi (30 dtk, sampel berlaku maks 5 mnt), %, jam ECD terukur, baris tanpa data; juga sheet Excel. Aplikasi berganti nama **Paningal Sense**.
- [x] 🆕 **27 Nov — Modul Trip Performance** (`core/trips.py`, `/api/wells/{id}/trips`, halaman 8): in-slip/out-of-slip per stand dari hookload & bit depth. Stand di rig PHR ±62 ft (double) → konfirmasi klien.
- [ ] Trip performance: panel otomatis di Live Monitor saat pompa mati + bagian di laporan; bending di panel yang sama (menunggu katalog string).
- [x] Konfirmasi klien 28 Nov: PHR racking **double 62 ft**; shift **06:00–18:00**; target gross **700 ft/jam, dipakai 75% = 525 ft/jam**; Navita **tidak** punya slip-to-slip.
- [x] 🆕 **28 Nov — Trip Performance ala SLB hal. 6–7** (dokumen "RTO Performa Best Practice"): siklus out-of-slip → out-of-slip, stand/joint per jam + rolling 5, in-slip & moving time vs MD per crew AM/PM, histogram, kotak median vs target (P75 / P25) dengan selisih %, gross speed vs 525 ft/jam, filter cased/open (shoe section), mode joint casing, hookload vs depth, interpretasi otomatis (hanya vs target manual). Target manual di Setting `trip_targets` (`GET/PUT /api/trip-targets`, audit).
- [x] 🆕 **28 Nov — Data tanpa Navita** (klien: saat tidak ada Navita dipakai streaming SLB / Halliburton, export selalu time-based): (1) **MW manual** per sumur (`GET/PUT /api/wells/{id}/mud-weight`, perm `mw_edit`, audit, pembanding mud density in streaming); (2) **survey generik** CSV/Excel (MD/Inc/Azi, satuan m, TVD & DLS minimum curvature bila tidak ada) + tabel MW generik; Excel (.xlsx) diterima di upload/zip; (4) **QC upload**: kanal kunci tidak terbaca = error, daftar kanal terbaca, konversi satuan, MW belum ada, waktu di masa depan, tanggal ambigu; pilihan zona waktu file WIB/UTC. Parser: tanggal + jam di dua kolom, dd/mm vs mm/dd ditebak, epoch ms, offset Z/+07:00, CSV `;`/tab, baris satuan generik, konversi metrik (m, kN, bar, L/min, SG, kN·m, m/h, m³). Perbaikan ikutan: `load_time` memaksa float (kanal kosong total → crash `derive_state`), langkah sampling NaN (1 sampel) di `classify`/detektor/ramalan. +7 test.
- [x] (3) **Alias kanal SLB / Halliburton diverifikasi dengan contoh file klien (28 Nov, `data/sample file/`)**:
  - **Zona waktu terbukti**: Halliburton menulis offset `+07:00` di setiap baris; file SLB (tanpa offset) = **GW339 6 Nov 17:25–20:14 WIB**, cocok dengan Navita GW339 pada geseran 0 menit (korelasi block position 0,98, SPP 0,98) → default WIB benar.
  - **Halliburton time-based** (CSV & LAS, `pasopati-indra_…`): `Depth` = **bit depth** (beda dari Hole Depth saat trip), `Flowrate` → flow in, `PWD Ann Press - EMW` → **ECD terukur**, `PWD Annular Pressure` → ANP; LAS menulis mnemonik berspasi (`Block Position.ft`) → parser diperbaiki. Data sparse (tiap kanal punya baris sendiri; SPP ±219 titik/2 jam, ECD 69 titik mud-pulse) → di-bucket 30 dtk. Ada spike ECD 82,7 ppg / ANP 15.367 psi (QC rentang). Kolom `Remarks` berisi event ("Connection at 3699 ftMD", "Take Survey") → belum dipakai.
  - **SLB time-based** (`8d50f3c.csv`, InterACT): `BHD` = hole depth, `GS_TDTRQ` = torque (1000 ft.lbf), `SWOB` negatif saat off-bottom. **Tidak ada hookload, flow in, bit depth**; ROP5 & torque semua -999 → minta SLB menambah kanal HKLD, TFLO, bit depth (DBTM/BDEP), ECD bila ada PWD.
  - **Survey resmi**: Halliburton = CSV laporan (`…MWD Survey.txt.csv`, bukan PDF), SLB = Excel laporan (header di baris ±22, sel header 2 baris "MD\n(ft)", "Azim Grid"). Parser kini mencari baris header di bawah blok judul. Baris "Projected to TD" ikut terbaca sebagai stasiun.
  - Regresi: 268 file arsip upload (189 LAS, 79 CSV) terbaca identik. +4 test (97 lulus).
- [x] 🆕 **28 Nov — Log vs depth (SLB hal. 5) di Trip Performance**: kolom **Deviation** (inklinasi + DLS dari survey, DLS/TVD dihitung bila kosong; `GET /api/wells/{id}/deviation`), kolom T&D sementara = hookload terukur per stand TIH/TOH, kolom Bending = placeholder; kedalaman ke bawah, shoe + area open hole, rentang default = kedalaman trip.
- [ ] Survey Halliburton = **PDF**, SLB = Excel official report (klien 28 Nov) → minta contoh keduanya; PDF perlu ekstraksi tabel.
- [ ] Halaman 5 SLB: 3 kolom vs depth — T&D (broomstick), bending moment (estimasi), deviation (DLS & inklinasi). Deviation bisa dari survey sekarang; T&D & bending menunggu **pipe tally** dari klien (template Excel sudah dikirim: katalog komponen, pipe tally bit→atas, rig, target).

### 28 Nov — paket `data/dokumenbaru-28-11-2026` (diekstrak ke `extracted/`, 11 GB)
- [x] Inventaris hash: 157 dari 183 file data **identik** dengan yang sudah di-ingest 19–27 Nov. Baru & di-ingest: GW339 Rec 01 (63.143 baris) + Rec 02 (2.998 baris, tanpa ECD) 20–27 Nov; **survey PDSI 53.2** (CSV Halliburton, 62 stasiun). File Rec 02/03 time-based kecil = header saja (kosong).
- [x] **BDSI 61 Rec 01 16–23 Nov (337 MB) tidak di-ingest**: klien (28 Nov) = rig di GULA-10; WID "Kopar-52" = label sisa. Isinya kegiatan pasca-TD GULA-10 (bit 6428–6467 di hole 6503 16–17 Nov, POOH 18 Nov, hole depth reset 0 pada 22 Nov), pompa ±2,5 jam, Rec 02 kosong → tidak ada label ECD. Ingest hanya bila dibutuhkan untuk monitoring.
- [x] Survey PDSI 53.2 stasiun MD 5407 / Inc 75,00 / Azi 135,00 = proyeksi di bit tanpa label → sempat dihapus lalu **dikembalikan** (klien: proyeksi dipakai untuk ECD ⓥ). 62 stasiun.
- [x] Baris proyeksi survey ("Projected to TD", "Proj to … CP", "Proj. to TD"): **revisi klien 28 Nov** — proyeksi di bit (stasiun terdalam file) DIPERTAHANKAN untuk ECD ⓥ; tergantikan saat survey berikutnya di-upload. Proyeksi di atas stasiun asli dibuang. SLB/Halliburton selalu menaruh proyeksi di bit tiap section.
- [x] `Data Sumur Training.xlsx` 28 Nov vs 24 Nov: BDSI 18 TD 4593 (14 Nov), BEKA-255 rig BDSI 60 & TD 4470; baris 10–13 (BLSE-055, MINAS-2212, MINAS-2211, BLSO-717) sudah ada di sistem sejak 27 Nov. Section (from_md) tidak berubah.
- [x] Retrain penuh (algo all, LOWO, 11 train, blind BDSI 60/GW339/BLSO-717) → **model v6 id 10 = identik v5 id 9** (tidak ada label ECD baru). RF LOWO MAE 0,259 (MW-only 0,294); blind MAE BDSI 60 0,243 · GW339 0,260 · BLSO-717 0,280. Lebih baik dari shadow v3 id 7 (LOWO 0,285; blind 0,294 / 0,272 / 0,356). Belum dipromosikan (perlu gate QC + persetujuan).
- [ ] Baris ber-ECD dibuang karena MW Rec 04 tidak ada: BEKA-254 962, ACS26 924, BDSI 60 173, BEKA-255 154, MINAS-2211 140, BLSO-717 132 → lengkapi MW (mud report / Sheet2) = tambahan label.
- [ ] Sampel tally (pipe/casing): BHA per komponen (OD/ID/panjang), DP 5" ID 4,276 (GW339) / 3,125 (BDSI 61), casing ID 8,921, TFA, nozzle → bisa dipakai untuk geometri annulus baseline hidraulik; belum diintegrasikan.
- [x] **Bug data BDSI 60 (Navita, 11–14 Nov, 12-1/4")**: kanal ECD berisi tekanan annulus (psi, 320–1070) & ANNPRESS berisi ECD (9,2–10,6 ppg). Parser kini menukar balik per baris bila ECD > 30 & ANP 6–20 (+ QC warn); alias mnemonik `ANNPRESS`. File di-ingest ulang (replace): ECD valid BDSI 60 1.180 → 2.845 titik. Pola hanya di BDSI 60. +1 test (98 lulus).
- [x] Log training "MW Rec 04 tidak ada" salah label: angka itu = baris ECD < MW − 0,05 (loss / MW salah titik), bukan MW kosong. Log kini memisah kedua alasan.
- [x] **Model v7 (id 11) = shadow** (bobot = v6; blind BDSI 60 kini n=2.545 MAE 0,253 vs MW-only 0,300; GW339 0,260; BLSO-717 0,280). v3–v6 diarsip.
- [ ] Klien sedang konsolidasi kanal ECD/ANNPRESS BDSI 60. Rentang tertukar (dtsrv WIB): **11 Nov 14:30:27 – 14 Nov 15:06:09**, bit 239–2.984 ft (section 12-1/4"), 1.665 titik. Normal: 9 Nov 09:59–13:17 (17-1/2") & 19–21 Nov (8-1/2").
- [ ] Upload survey mengganti SELURUH survey sumur: aman untuk Navita Rec 07 / laporan kumulatif, tapi file per-section (mis. Halliburton "12.25in HS" mulai MD 1732) akan menghapus stasiun section atas → perlu mode gabung per rentang MD.
- [ ] **ECD < MW (bukan MW kosong)** — ditanyakan klien: ACS26/MANGGA 0004 924 titik (terbanyak 30 Okt 06:57–14:22 WIB, bit 735–1081, MW 9,50 vs ECD 9,27); BEKA-254 962 titik (25–30 Jul section 17-1/2" & 12-1/4" awal, selisih 0,1–0,7; **6–7 Agu 22:38–03:15 hole 3723–3733: MW sistem 10,2 padahal tabel klien 8,7 sejak 3724** → pergantian MW saat landing perlu berbasis waktu, bukan kedalaman + lag).

## 28 Nov — Pack-off vs ECD ⓥ, MW DDR GW339, loss PDSI 53.2
- **Validasi 13 sumur (ECD terukur):** saat detektor SPP pack-off aktif, residual ECD terukur − ECD ⓥ ≈ 0 (blind BDSI 60 −0,24); korelasi residual~ΔSPP 0,01. Saat ECD terukur melonjak (resid > 0,3, 1,4% data) hanya 12% bersamaan flag SPP. ⇒ kenaikan SPP mayoritas dari motor/bit, bukan annulus. ECD ⓥ (RF) tidak ikut spike (rentang ≤ 0,18 ppg di event DDR GW339) — by design + pohon tidak ekstrapolasi.
- GW339 event DDR 17–21 Nov: semua tertangkap detektor pack-off/torque/overpull (17 Nov pertama 14:48; 18 Nov 03:09, 07:06, 14:25; 20 Nov 21:36; 21 Nov 00:37).
- MW GW339 dari DDR (WIB): 16 Nov 12:00 → 9,0 · 18 Nov ~01:30 → 9,5 (mixing 17 Nov 22:00–18 Nov 01:30) · 18 Nov ~06:30 → 9,7 (mixing 04:30–06:30; mud rpt 06:00) · 19 Nov ~04:15 → 10,0 (mixing 02:15–04:15; MW in=out 10,0 saat CHC 13:30). **Butuh fitur MW berbasis waktu.**
- ACS26 MW 0–1082 ft dari DMR 02/03 (8,7/8,8/9,0) ditambahkan manual. Model v8 (id 12, candidate): LOWO 0,257, blind BDSI60 0,265 / GW339 0,256 / BLSO-717 0,242 (v7: 0,253/0,260/0,280). Belum dipromosikan.
- PPFG GW339 v1 dikonfirmasi klien → perlu approve (user, via UI PPFG; auto-approve dari CLI ditolak).
- PDSI 53.2: data di sistem hanya 6 Nov 07:45 – 10 Nov (1 mnt, tanpa ECD, setelah TD). Loss "awal stand saat survey" terjadi saat drilling → di luar data. Butuh Rec 01 periode drilling + PWD memory. PDSI 53.2 tanpa PPFG (bukan Navita).
- **MW berbasis waktu (selesai 28 Nov):** tabel `mud_weight_change` (ts, mw, remark) + `PUT /wells/{id}/mud-weight/changes` + editor di Data Upload. Berlaku sejak ts sampai MW per kedalaman berubah di lubang BARU (re-traverse sesudah reset hole depth diabaikan). Tidak terhapus upload Rec 04. Terisi: BEKA-254 6 Agu 14:00 8,7 (RDIF, jam perkiraan dari ECD terukur); GW339 16 Nov 12:00 9,0 / 18 Nov 01:30 9,5 / 18 Nov 06:30 9,7 / 19 Nov 04:15 10,0.
- Model v9 (id 13) = SHADOW sejak 28 Nov (v7 id 11 archived). Uji ulang blind dgn MW terbaru: BDSI 60 MAE 0,250 vs v7 0,253 (P90 0,453 vs 0,496), GW339 0,257 vs 0,260, BLSO-717 0,243 vs 0,280; dalam pita 88–93%.
- BEKA-254 sisa ECD<MW: 28 Jul 478, 30 Jul 168, 25 Jul 75 baris (12-1/4", MW 10,2 per DMR-010) — perlu cek DMR 25–30 Jul.
- Sumur lain dengan pola ganti lumpur di shoe (BDSI 18 9–11 Nov, BDSI 21, BEKA-255, MINAS-2211) bisa diperbaiki dengan jam displacement dari DMR.
- PDSI 53.2: PWD memory tidak ada (BHA tertanam, stuck). Alternatif: data permukaan resolusi 1 dtk periode drilling + estimasi surge saat break circulation / pipa turun dari gel strength (DMR) + geometri.
- **Learning curve (28 Nov, RF, blind gabungan):** 2 sumur 0,338 · 4: 0,320 · 6: 0,243±0,031 · 8: 0,298 · 10: 0,263 · 11: 0,253 → kemiripan sumur > jumlah. Drop-one: paling membantu BDSI 18 (+0,031), BLSE-055 (+0,030; GW339 +0,072, sama lapangan Balam), ACS26 (+0,013); BDSI 61 (21k baris) −0,013. Bobot per sumur (setara / 1/√n) lebih buruk (0,273 / 0,267) → tidak dipakai.
- **Fitur hole_size (28 Nov, usulan klien "hidrolika = TVD, MW, APL, hole size"):** ditambahkan ke FEATURES. v10 (id 14, candidate): blind BDSI 60 0,240 (v9 0,250), GW339 0,247 (0,257), BLSO-717 0,225 (0,243); P90 dan cakupan pita membaik; LOWO 0,258. Belum dipromosikan. Berikutnya: OD pipa/BHA (tally) & rheologi PV/YP (DMR) sebagai fitur.
- **Kalibrasi ECD ⓥ ke PWD terakhir + smoothing (28 Nov, selesai):** `predict_frame` → `ecd_model` (mentah; detektor residual & lonjakan ECD ⓥ, evaluasi) dan `ecd_pred` (tampil/margin) = median kausal 2,5 mnt + offset EWMA (half-life 10 mnt) residual PWD terakhir, meluruh exp(−umur/6 j), reset tiap ganti hole size. Analisis memuat riwayat 12 j. Uji end-to-end (blind, PWD dihapus bergantian 6 j): MAE 0,242 → 0,178 (0–10 mnt 0,092; 10 mnt–1 j 0,107; 1–3 j 0,149; 3–6 j 0,217); P90 0,428 → 0,353; BLSO-717 netral. Rathole fase 1 memakai calibrate=False.
- **Perbaikan MW berbasis waktu:** perubahan menyimpan `hole_md` (hole_reached_robust 72 j sebelum ts) dan lepas saat lubang menembus titik Rec 04 berikutnya dengan MW berbeda → sama di jendela monitor 12 j & analisis sumur penuh (sebelumnya monitor GW339 17 Nov memakai 10,3 → ECD ⓥ 11,14; sekarang 9,0 → 9,99).
- Bug lama diperbaiki: jendela tampilan kosong (data terputus) tapi riwayat ada → monitor IndexError.
- **v10 = SHADOW (28 Nov)**, v9 archived.
- **Offset sensor PWD (28 Nov, selesai):** setting `pwd_offset_ft` 40 (pita s/d 45), kolom section `pwd_offset_ft` per run (dari tally). Kolom frame `sensor_md` = bit − offset; label Live Monitor "PWD @ bit − 40 ft"; caveat rathole (bagian terbawah & sumbatan di bit tidak terbaca PWD).
- **Pita ECD di bawah sensor saat pack-off (28 Nov, selesai):** `ecd_po` = ECD acuan + α·ΔSPP/(0,052·TVD), α = `po_transmission` 0,2 (sementara; GW339 17–24 Nov tanpa loss → α ≤ 0,2: 1/1.344 titik > FG draft; α 1 → 302 titik); `ecd_po_hi` = sumbatan total (info). Hanya saat detektor pack-off aktif; catatan di episode (po_note), flag MELEBIHI FG hanya dari estimasi. GW339: 17 Nov 20:01 10,1 → 11,9 ppg (batas atas 19,7). Kalibrasi ulang α dengan event pack-off sumur lain (terutama yang disertai loss).
- **PPFG tanpa file Rec 03 (28 Nov, selesai):** Formasi & FG → "Input PPFG manual (MD)": interval MD atas–bawah + PP/SFG/FG min/FG max/formasi, bisa tempel dari Excel; TVD dari survey bila dalam rentang. Centang "sudah approved di sumber" (admin/geomech) → langsung approved, versi lama superseded, audit `ppfg_approve_source`. Centang yang sama di upload Rec 03. Belum: input TVD + survey plan (tunggu jawaban klien MD/TVD).
