# auto-pr-social v1.2

Bot automation untuk **PR.SOCIAL** — GUI desktop modern, TUI legacy, auto-registrasi
akun, multi-akun dengan rotasi cerdas, goal komisi harian, dan notifikasi Telegram.
Dipakai lewat **Public API v1 resmi** (`api.pr.social/api/v1`) — jalur otomasi yang
disupport platform.

## Fitur

### 🖥 GUI modern (`gui` — default)
Aplikasi lokal bergaya desktop: server HTTP stdlib di `127.0.0.1` + SPA HTML/CSS/JS
modern yang otomatis dibuka dalam **jendela Chromium app-mode** (Brave/Chromium/Chrome
yang terpasang atau Playwright Chromium) atau browser default. Tema gelap
slate/indigo/emerald, sidebar di layar lebar dan sidebar minimize (drawer) di layar sempit, toast,
modal, dan pencarian/filter di tabel. Tanpa framework server tambahan (core tetap
stdlib-only).

**Layout responsif:** seluruh halaman diuji pada lebar desktop (1440), tablet
(690/1024), dan ponsel (390/320) tanpa overflow horizontal. Di layar ≤920px
daftar **Akun Sosial** berubah menjadi kartu ringkas (platform, username, aksi,
status/check/konfirmasi, kontrol worker/single, dan metrik dalam satu kartu
padat; desktop tetap berupa tabel), sedangkan tabel lain di layar ≤680px
berubah menjadi kartu bertumpuk dengan label field, toolbar menjadi grid tombol
yang tetap berlabel, dan KPI dashboard 2 kolom. Di layar ≤920px bottom-nav diganti **sidebar minimize (off-canvas drawer)** dengan tombol pemicu ramping (tab super tipis 22×46px bergradien halus di **tengah sisi kiri** layar dengan ikon hamburger beranimasi menjadi X, aliran gradien di tepi, kilau berjalan, dan bar bergelombang halus); ketuk untuk membuka drawer berisi seluruh menu (ikon + label + badge + submenu + Alat cepat). Pemicu bergeser menjadi handle tutup di tepi kanan drawer; klik scrim, tombol `Esc`, memilih menu, atau memperlebar layar ke desktop otomatis menutupnya. **Sidebar v3:** header brand
tetap di tempat; hanya daftar menu **Workspace** yang bisa digulir (scrollbar
tipis, header & footer tidak ikut bergulir). Bagian bawah sidebar (Alat cepat,
kartu status worker, tombol Keluar) dipisah dengan divider dan tetap terlihat.
**Alat cepat** dapat di-hide/show lewat header-nya (badge jumlah + chevron;
preferensi tersimpan di `localStorage`); pada tinggi jendela <860px otomatis
terlipat saat pertama dibuka agar ruang scroll Workspace lebih luas (contoh
700px: 287px vs 162px saat terbuka). Di 921–1240px sidebar menjadi rail ikon
ringkas dengan Alat cepat tetap berupa ikon; ≤920px menjadi sidebar minimize (drawer) dengan pemicu di tengah sisi kiri.

**Mode ringan (default, hemat laptop):** tanpa aurora animasi/blur/backdrop-filter,
tanpa glow & transisi berat; polling adaptif (idle ~2.5 detik, saat auto daftar
berjalan ~1.2 detik), berhenti saat tab tersembunyi, dan DOM hanya di-render ulang
bila data benar-benar berubah. Tombol **Mode ringan** di topbar bisa dimatikan
untuk kembali ke tampilan penuh (tersimpan di localStorage). Di mode penuh,
garis aksen di bawah header topbar dan header brand sidebar sama-sama
menampilkan animasi warna berjalan dengan kilau yang menyapu; di mode ringan
garisnya tampil statis.

**Indikator status & tombol pause topbar:** pil status worker tampil sebagai
kaca dengan border gradien — hijau saat **Running**, amber saat **Paused**,
merah saat server terputus — dengan dot bercahaya. Di mode penuh, pil Running
menampilkan ripple pada dot, napas glow, dan kilau menyapu; tombol
pause/resume di sebelahnya memakai bahasa visual yang sama (ikon play amber
saat paused, ikon pause hijau saat running).

**Diagnosa sistem (topbar):** tombol **Diagnosa** di topbar memanggil
`GET /api/diagnose` (read-only, tanpa mengubah konfigurasi/akun) lalu membuka
modal laporan kesehatan dengan ring skor (0–100), badge status keseluruhan,
chip ringkasan (lulus/peringatan/masalah/info), daftar **Perlu ditangani**
berisi temuan `warn`/`bad` dengan tombol perbaikan yang menutup modal lalu
langsung membuka halaman terkait, 6 grup pemeriksaan (**Sistem & Koneksi**:
token/endpoint/Playwright/executor/IMAP; **Worker**: proses, jeda, mode aktif,
akun single efektif, sesi ditolak, siklus tertunda; **Akun & Sesi**: pemuatan
data + ringkasan; **Layanan & Platform**: layanan API, platform live &
kesegaran sinkron; **Aktivitas & Pembayaran**: ringkasan order & goal;
**Keamanan & Penyimpanan**: izin file config/sesi/state/kredensial), serta
kartu kesehatan **per akun** — status PR.Social (`check_status`/`check_reason`),
sakelar worker, status mode single, sesi yang ditolak worker, dan pemeriksaan
file sesi Instagram (ada/tidak, kosong, izin longgar, validitas, cookie
`sessionid`, masa kedaluwarsa, jumlah cookie, umur pembaruan). Tersedia tombol
**Periksa ulang** dan **Salin laporan** teks; laporan tidak pernah memuat token,
cookie, atau password mentah (token hanya tampil ter-mask).
Temuan izin file longgar (config, sesi browser, state, kredensial) bisa langsung
diperbaiki dari modal lewat tombol **Perbaiki izin (0600)** — memanggil
`POST /api/diagnose/fix` yang hanya menerima target whitelist (`config`, `state`,
`sessions`, `creds`) dan menjalankan `chmod 0600`, lalu otomatis memeriksa ulang
dan memperbarui skor. Penulisan `state.json` juga kini selalu memakai mode 0600
sehingga izin tidak kembali longgar setelah worker menyimpan state.
**Animasi loading diagnosa:** saat pertama dibuka tampil radar pulse dengan
tiga cincin, bar progres menyapu, garis scan di bawah header, dan teks tahap
pemeriksaan yang berganti (konfigurasi/token → worker → akun & sesi → layanan &
platform → aktivitas & keamanan); saat **Periksa ulang** atau setelah perbaikan,
laporan lama ditutup overlay kaca "Menganalisa ulang…" dengan animasi yang sama.
Durasi tampil minimal ±0,65 detik agar transisi tetap halus. Di mode ringan
cincin pulse/glow/scanline dimatikan (bar progres tetap berjalan sebagai
indikator fungsional), dan `prefers-reduced-motion` menonaktifkan animasi.
**Dot peringatan di tombol Diagnosa:** `/api/state` menyertakan ringkasan
`health` (skor, status, jumlah peringatan/masalah dari diagnosa, di-cache ±1,5
detik). Tombol Diagnosa menampilkan dot **kuning** bila ada peringatan dan
**merah** bila ada masalah/sesi Instagram ditolak/ditahan; dot berdenyut di mode
penuh dan statis di mode ringan/`prefers-reduced-motion`. Tooltip tombol
menyebut jumlah temuan + skor diagnosa, dan dot hilang otomatis setelah masalah
diperbaiki. Saat ada sesi Instagram ditolak/ditahan, modal di atas juga
menampilkan temuan di grup Worker/Akun & Sesi, kartu akun terkait, dan daftar
**Perlu ditangani**.
Kartu grup & akun menjadi satu kolom di layar ≤700px.

**Notifikasi toast:** semua toast muncul di pojok **kanan bawah** dan menumpuk
ke atas; di layar ≤920px tetap di kanan bawah dengan jarak tepi, dan di ponsel
≤680px melebar penuh dengan jarak tepi 10px.

**Dropdown pilihan:** seluruh `<select>` di semua halaman (strategi worker,
filter status Tugas Saya / Akun Sosial / Tugas & Layanan, mode & verifikasi
email di Generate Akun, aksi goal harian) memakai menu kustom bertema gelap:
chevron berputar saat terbuka, opsi terpilih bertanda centang gradien,
hover/aktif halus, navigasi keyboard (↑/↓/Home/End/Enter/Esc + ketik untuk
lompat), pencarian otomatis untuk daftar panjang (mis. 100+ platform), serta
bottom sheet dengan backdrop pada layar ≤640px. Elemen `<select>` asli tetap
menyimpan nilai sehingga event `change`, form, dan API tidak berubah.

Menu:

1. **Dashboard** — worker control (pause/resume, strategi, refresh layanan),
   **Pusat otomasi** (`#dashAutomationHub`) yang menyatukan kontrol otomatisasi
   utama tanpa pindah menu: status + **Pause/Resume** worker, sakelar mode
   **Batch/Single/Traffic** (sinkron dua arah dengan tabel Mode worker),
   sakelar **Auto scrape** + **Refresh** PR.Social, serta izin live, filter
   platform/aksi/limit, **Mulai auto**, dan **Hentikan auto** Worker Web, plus
   kartu **Alat PR.Social** yang menyalakan/mematikan otonomi Alat (PR Surf,
   Web Worker, aplikasi) dengan sakelar identik di hero halaman Alat.
   Sakelar izin live dan mulai auto tetap memakai dialog konfirmasi yang sama
   dengan halaman Worker Web; stop tidak butuh konfirmasi; pilihan filter
   diingat selama sesi dan pembaruan status langsung mencerminkan state tanpa
   menimpa pilihan pengguna. Di ponsel hub tampil sebagai kartu vertikal padat
   dan ID kontrol lama tetap dipertahankan,
   KPI resmi hasil **scrape read-only halaman Worker PR.Social** memakai sesi web
   tersimpan di `sessions/` (2 kolom di ponsel): **Penghasilan hari ini** (plus
   `on_check` resmi yang belum masuk saldo), **Saldo PR.Social** (saldo, dana
   ditahan/frozen, bisa ditarik sekarang, dan jadwal cair berikutnya), serta
   **Total resmi all-time** (jumlah tugas & akun bekerja). Scrape berjalan di
   background tiap `prsocial_scrape.interval_seconds` (default 60 detik) dengan
   cache di memori, fallback cepat ke endpoint Cabinet API (tanpa browser), dan
   tombol **Refresh scrape** di catatan sumber penghasilan (endpoint
   `POST /api/prsocial/refresh`). Saklar **Auto scrape ON/OFF** di catatan yang
   sama menghentikan/menyalakan scrape berkala tanpa restart (endpoint
   `POST /api/prsocial/auto`, tersimpan ke `prsocial_scrape.enabled` di
   `config.json` 0600); saat OFF, tombol Refresh scrape tetap bisa mengambil
   data manual sekali. Bila scrape belum/tidak tersedia, kartu turun
   ke ledger lokal **Cair langsung** (hanya settlement instan dari respons API
   — bukan saldo wallet PR.Social) disertai jumlah `on_check` + estimasi reward;
   status sumber, waktu scrape, dan error terakhir selalu terlihat jujur di
   catatan tersebut. Data yang ditampilkan hanya angka ringkasan — token,
   cookie, API key, dan email tidak pernah dikirim ke UI/log. Like/Follow
   Instagram dibayar setelah verifikasi PR.Social (`on_check`), ditahan 24–48 jam
   sebelum bisa ditarik, dan saldo/status final resmi ada di PR.Social (tautan
   ke Riwayat PR.Social).
   Kartu **Goal harian** bisa diatur langsung lewat tombol pensil (target USD +
   aksi saat tercapai: `notify` atau `stop` worker) — tersimpan ke `config.json`
   (0600), langsung berlaku di worker, dan menampilkan persentase, progress bar,
   serta sisa target dari penghasilan resmi hari ini (scrape PR.Social) bila
   tersedia, atau cair langsung lokal (settlement instan API) sebagai fallback.
   Isi `0` untuk menonaktifkan target,
   kartu **Mode worker** berupa daftar mode (Batch/Single/Traffic) dengan ikon,
   badge status (Berjalan/Di-pause/Nonaktif), statistik cycles & terakhir,
   **switch Aktif/Nonaktif** per mode (tersimpan ke `config.json` dan berlaku
   langsung tanpa restart), serta footer Worker/Strategi/Uptime; kartu **Akun
   teratas** & **Layanan teratas** berupa daftar peringkat dengan avatar/ikon
   platform, progress bar relatif, reward/earnings, dan footer ringkasan —
   tinggi kartu dalam tiap baris grid disamakan (termasuk KPI) sehingga garis
   bawah kartu sejajar dan lebarnya konsisten; kartu **Mode worker** juga
   memuat pemilih akun mode single (chip akun terhubung, sinkron dengan
   **Akun Sosial** dan `single.accounts`; akun worker off ditandai `OFF`);
   live activity log (rail platform live ada di menu **Tugas & Layanan**).
   **Live activity** kini punya
   filter level (Semua/Info/Peringatan/Error), pencarian, auto-scroll **Ikuti**
   (otomatis jeda saat digulir ke atas dan menandai jumlah log baru), tombol
   **Salin**, tautan target yang bisa diklik, badge mode/akun, serta klik baris
   untuk menyalin log. Tombol **Mode mengambang** di kartu Live activity
   membuka log yang sama di jendela modal mengambang di tengah layar (bisa
   diseret lewat header di desktop, filter/cari/Ikuti/Salin tetap interaktif,
   tutup lewat tombol, backdrop, atau Esc; di ponsel hampir penuh layar). Jika sesi Instagram kedaluwarsa atau ditahan verifikasi
   manusia Instagram, akun dijeda otomatis dan muncul peringatan dengan tombol
   **Perbarui @akun** / **Import @akun**.
2. **Akun Sosial** — daftar akun terhubung + status/check/followers/posts/tasks,
   pencarian & filter status, tombol **Hubungkan akun** (modal: pemilih platform
   berikon dengan pencarian + daftar live/katalog lengkap, username/URL profil;
   platform dari URL dideteksi otomatis, multi-baris/koma didukung), tombol
   **Perbarui Cookie** (membuka jendela browser login Instagram; setelah login
   manual, cookie otomatis disimpan ke `sessions/instagram_<akun>.json` 0600,
   akun ditautkan + `single.accounts`, dan worker lanjut otomatis) serta
   **Import Cookie IG** (unggah file / tempel JSON cookie Instagram: sesi
   disimpan 0600, diverifikasi headless, lalu akun ditautkan otomatis ke API
   key + `single.accounts`), tombol lepas akun per baris dengan konfirmasi,
   muat ulang. Tampilan baru: hero ring kesiapan akun (aktif / perlu perhatian /
   siap menerima tugas), chip statistik berwarna (Total/Active/Unlinked/Banned),
   tombol salin username per baris, dan di layar ≤920px setiap akun menjadi
   kartu ringkas dua tingkat dengan platform + username + aksi di atas,
   Status/Check/Konfirmasi di tengah, kontrol Worker/Single, lalu metrik
   Followers/Posts/Tasks sejajar; username panjang dipotong dengan ellipsis
   agar tidak menimbulkan overflow (desktop tetap tabel rapi dengan ellipsis
   username). Chip statistik di layar ≤920px rata tengah, dan bagian **Akun
   sosial web terhubung** memakai daftar baris ramping (platform + username +
   status, lalu badge Default/Worker Web + metrik + tanggal verifikasi) alih-alih
   kartu tinggi.
   **Kontrol worker per akun:** setiap baris punya sakelar **Worker On/Off**
   (`accounts.disabled` di `config.json`) dan tombol **Single Pilih/Dipilih**
   (`single.accounts` + `single.explicit_selection`). Akun **Worker Off**
   dilewati worker: order batch untuk akun itu langsung dilepas (`/ignore`)
   dan tidak dijalankan, sedangkan mode single melewati akun tersebut; mode
   traffic tidak memakai daftar akun terhubung. Pilihan **Single** menentukan
   akun yang dipanggil `/getOrder` saat mode single aktif (akun yang Worker
   Off tetap tidak dieksekusi walau dipilih). Ringkasan jumlah worker on/off
   dan single dipilih tampil di panel kontrol di atas tabel.
   **Penting:** akun yang dihubungkan di *Profil dan keamanan* web PR.Social
   terpisah dari akun Worker API — API tidak menampilkannya (respons
   `/accounts/add` berisi `on_site`). Untuk dipakai auto-pr-social, lepas akun
   dari profil web lalu hubungkan ulang lewat **Hubungkan akun** di sini atau
   **Worker → Akun → Tambah akun** di PR.Social. GUI/CLI/TUI sekarang
   menampilkan petunjuk ini saat `on_site` muncul.
   Tabel akun juga menampilkan kolom **Konfirmasi** (state Instagram
   `none/checking/waiting/failed/confirmed`) + peringatan bila akun aktif belum
   terkonfirmasi. PR.Social mensyaratkan like pertama yang **benar-benar
   dilakukan** dan terverifikasi sebelum tugas berbayar bisa diproses; selama
   belum terkonfirmasi, order bisa ditolak `account_not_confirmed` dan laporan
   `on_check` dibayar `$0.00`.
3. **Tugas Saya** — ledger lokal order yang diambil worker (`/getOrders` /
   `/getOrder`) dan status jujurnya: **Diambil**, **On check** (sudah dilaporkan,
   menunggu verifikasi PR.Social), **Cair langsung** (settlement instan dari
   respons API), **Dilepas**, **Gagal**. Kartu estimasi pending `on_check`
   menegaskan angkanya hanya estimasi reward dan belum tentu semua diterima.
   API worker tidak menyediakan rekonsiliasi status final per order, jadi
   `on_check` yang kemudian diterima PR.Social tidak berubah menjadi “Cair
   langsung” di ledger lokal — cek status final, riwayat, dan saldo di situs
   PR.Social. Ada hero ringkasan (total order, estimasi pending, cair langsung),
   distribusi status (bar bertumpuk + legenda), kartu statistik berikon, panel
   pencarian + filter status + chip cepat (Semua/Diambil/On check/Cair langsung/
   Dilepas/Gagal), tabel baris berdesain (rail status, chip action, ID order
   bisa disalin, tipe target, label reward), pagination 30 baris per halaman
   dengan tombol **Muat N lagi** (`N` sisa baris), serta tautan ke riwayat resmi
   **PR.Social → Untuk pengembang → Riwayat** (`https://pr.social/worker/history`).
   Di layar ≤680px tampilan dipadatkan: hero satu baris dengan total di kanan,
   peringatan info/`on_check` dipangkas 2 baris (tautan riwayat jadi ikon),
   ringkasan status memakai 4 chip kecil + strip pending (legenda
   disembunyikan karena duplikat), panel cari + muat ulang satu baris dengan
   chip filter cepat (pemilih status tetap sinkron), dan tiap tugas menjadi
   kartu padat 4 baris tanpa label — status/waktu/reward, layanan/akun,
   order/target, keterangan — dengan target & keterangan satu baris
   berelipsis (teks lengkap di `title`). Isi `#tasksTableBody` menjadi area
   gulir sendiri dengan tinggi terbatas (`clamp(230px, 45dvh, 420px)`) dan
   `overscroll-behavior: contain`, sehingga halaman tidak memanjang mengikuti
   jumlah tugas; header kartu, filter, dan tombol **Muat lebih banyak** tetap
   di tempat. Semua ID, filter, pencarian, salin order, dan pagination tetap
   sama.
   **Penting:** halaman “Tugas saya” di situs (`pr.social/my-tasks`) hanya
   menampilkan tugas akun *profil web*, bukan tugas API key. Tugas API key
   memang tampil di `/worker/history` setelah dipaste key-nya di `/worker`,
   bukan di `/my-tasks` atau `/profile`. 8 tugas `akuncontoh` yang sudah
   dilaporkan tercatat `$0.00` karena akun belum terkonfirmasi (lihat catatan
   executor di bawah).
4. **Tugas & Layanan** — daftar layanan + reward, available, delay, jumlah akun
   aktif per platform; hero inventaris (layanan berstok, total order tersedia,
   platform API, reward tertinggi saat ini); chip statistik; chip action berwarna
   (like/follow); pencarian/filter seluruh platform PR.Social; tombol
   **Hubungkan** per baris langsung membuka modal link dengan platform sudah
   terisi; refresh layanan; rail platform live + **Sync platform**. Di ponsel
   setiap layanan tampil sebagai kartu dengan reward di kanan atas, detail
   layanan, action/available/delay, ID, jumlah akun, dan tombol Hubungkan.
5. **Generate Akun** — submenu dua tujuan:
   - **Akun PR.SOCIAL** — auto-registrasi PR.SOCIAL dari dalam GUI: jumlah, prefix,
     mode email (**plus addressing** `nama+prs001@gmail.com` dengan tag kustom,
     **email asli** tanpa tambahan untuk 1 akun, **domain** catch-all, atau **file**
     daftar email) dengan preview alamat langsung di form, referral, verifikasi IMAP
     opsional (host, port, user, app password), browser **Tampil** (default,
     disarankan) atau **Headless**,
     auto-claim API key. Cloudflare Turnstile ditangani otomatis lewat Playwright
     Chromium. Status live + elapsed + log, hasil tersimpan, riwayat akun, dan tombol
     **Pakai token** untuk mengganti token aktif di `config.json` (token lama tetap
     dipakai sampai kamu memilih). Password/full token tidak pernah dikirim ke UI.
     Hero menampilkan badge stack (Playwright Chromium, IMAP opsional, chmod 600);
     riwayat akun PR.SOCIAL dan kredensial platform menjadi kartu bertumpuk di
     ponsel dengan tombol aksi tetap di bawah kartu.
   - **Akun Platform** — auto-daftar akun platform pihak ketiga (Instagram, TikTok,
     X, GitHub, Reddit, Pinterest, LinkedIn, Facebook, YouTube, Mastodon, Bluesky,
     dll). Mode default **Otomatis**: kredensial lokal (username unik, email
     plus addressing/email asli/domain/file, password acak) dibuat lalu Playwright
     membuka situs
     pendaftaran resmi, mengisi formulir multi-langkah, mengambil kode OTP/tautan
     verifikasi lewat IMAP, dan melanjutkan otomatis setelah CAPTCHA diselesaikan
     di jendela browser **tampil**. Ada progress bar, log live, tombol **Hentikan**,
     status per akun, **Daftarkan yang belum**/retry per baris, serta mode
     **Kredensial saja** untuk bundel tanpa mendaftar (tetap tersedia). Semua
     status jujur: checkpoint verifikasi nomor HP Instagram (SMS/WhatsApp) tidak
     bisa dilewati otomatis — engine mengenalinya, mencoba beralih ke verifikasi
     email bila situs menawarkan, lalu berhenti dengan saran perbaikan (pakai
     jendela Tampil, IP rumah/4G tanpa VPN/proxy, email unik per akun, jangan
     daftar beruntun). Semua
     tersimpan di `generated_platform_accounts.json` (chmod 600), bisa
     reveal/salin/hapus. Status jujur: `terdaftar`, `perlu verifikasi`,
     `perlu tindakan`, `gagal`, `dibatalkan`; platform yang mewajibkan nomor HP
     (Telegram, WhatsApp, WeChat, Max, Threads) langsung ditandai perlu tindakan.
6. **Bantuan** — pusat bantuan bergaya modern untuk pengguna awam:
   - **Cek kesiapan setup** live (6 kartu status: token PR.Social, akun
     terhubung, executor, sesi Instagram, worker, email IMAP) dengan badge
     ringkasan dan tautan langsung ke halaman perbaikan; diperbarui otomatis
     dari data aplikasi.
   - **Mulai dari sini — 4 langkah** untuk alur pertama kali (hubungkan akun →
     atur mode → pantau tugas → cek pembayaran).
   - **Panduan topik** (10 kartu) dengan ringkasan bahasa sederhana dan
     langkah yang bisa dibuka/tutup (accordion) tanpa meninggalkan halaman.
   - **Solusi masalah** (8 tanya jawab accordion) untuk gejala umum seperti
     penghasilan `$0.00`, tugas `ignored`, sesi IG kedaluwarsa / “Confirm
     you're human”, worker diam, generate gagal, dan keamanan data.
   - **Aturan aman & lokasi penyimpanan data** (izin `0600` dan path aktual dari
     konfigurasi) serta **kamus istilah** (token, cookie, executor, on_check,
     settled, Playwright, IMAP).
   - Pencarian real-time multi-kata yang mencakup panduan + tanya jawab +
     istilah (shortcut `/`, `Esc` untuk membersihkan), chip topik dengan
     penghitung item, tombol reset saat tidak ada hasil, shortcut keyboard,
     perintah CLI dengan tombol **Salin**, tautan cepat, serta info
     versi/config. ID `helpConfigInfo`/`helpCatalogCount` dipertahankan.

**Katalog & live platform**: GUI membawa katalog lengkap 103 platform PR.Social
(`prsocial/platforms.py` + `prsocial/web/platforms.js`, diekstrak dari bundle
resmi PR.Social) dengan ikon & warna brand. Bila folder `sessions/` berisi sesi
browser PR.Social yang masih login, tombol **Sync platform** / refresh memuat
daftar jaringan live dari cabinet PR.Social (jumlah order aktif per platform)
tanpa membocorkan cookie ke state/log; tanpa sesi, katalog tetap berfungsi penuh.

**Worker Web / tugas eksternal (eksperimental):** halaman **Worker Web** menjalankan tugas non-Instagram (GitHub/X/TikTok/Telegram) lewat sesi browser platform tersimpan dan endpoint web PR.Social, terpisah dari worker API key resmi (ledger `external_state.json` 0600, statistik, dan menu sendiri) sehingga eksekusi web dan API resmi bisa berjalan bersamaan tanpa saling mengunci. Grid **Sesi browser** menampilkan seluruh platform katalog PR.Social: platform yang punya adapter eksekusi (GitHub, X/Twitter, TikTok, Telegram) bisa connect/import, sedangkan platform lain ditandai **“belum didukung”** dengan tombol nonaktif. Adapter Telegram menjalankan aksi **join** kanal publik (`web.telegram.org/k/#@username`) dan memvalidasi sesi dari `localStorage` Web K (`account1`…`account4` / `dcN_auth_key`) karena Telegram tidak memakai cookie login biasa; import menerima JSON storage state Playwright (`{"cookies":[],"origins":[...]}`). Katalog hanya dimuat untuk platform yang sesi browser-nya valid; tab tugas dipisah per platform. Grid **Sesi browser** menampilkan platform yang didukung secara default, dengan tombol **“Tampilkan semua platform”** untuk membuka platform katalog lain (tersimpan di localStorage browser) dan **“Sembunyikan yang belum didukung”** untuk melipatnya kembali. Tab platform di **Katalog read-only** memakai pola hide/show yang sama (`Tampilkan semua platform` / `Sembunyikan yang belum didukung`) dengan status terpisah di localStorage, serta otomatis memilih tab platform didukung saat tab yang belum didukung disembunyikan. Batas eksekusi default **tanpa batas** (`0` = semua tugas; isi angka untuk batas opsional per run/katalog) dan katalog dipaginasi sampai habis. Aksi live tetap butuh izin live + konfirmasi eksplisit; auto eksekusi berjalan di background dengan konfirmasi, bisa dihentikan kapan saja tanpa konfirmasi, dan melakukan **auto konfirmasi** tugas pending (`verify_pending`/`pending_review`) lewat `api-check` PR.Social atau, untuk tugas screenshot, lewat upload screenshot asli + polling status `/api/cabinet/my-tasks/list` (`approved`/`rejected`/`pending_review`) tanpa membatalkan order yang sudah terlanjur dijalankan — status sementara seperti `not_found`, `rechecking`, `queued`, `attempts_exhausted`, dan kegagalan koneksi/auth disimpan pending untuk dicek ulang. Counter hanya naik setelah verifikasi DOM + PR.Social. Adapter X/Twitter mendukung **follow**, **like**, dan **balasan/komentar** (`comment`/`comment_custom`): kontrol X ditunggu sampai hidrasi React selesai sebelum diklik, like/follow diverifikasi ulang setelah reload, dan komentar ditulis ke composer resmi X lalu dicek muncul di halaman tweet. Tugas screenshot mengambil tangkapan layar viewport asli setelah aksi terverifikasi, meng-encode WebP/JPEG (maks sisi 1920, ≤440 KiB) dengan `orig_hash` SHA-256 dari PNG asli, lalu mengunggahnya ke endpoint submit PR.Social; screenshot palsu/diedit tidak pernah dibuat. Di layar ≤680px tampilan dibuat ringkas dan minimalis: hero satu baris dengan metrik 5 kolom rata tengah (di ≤350px baris Ledger penuh), kartu `ext-exec-card` dan `ext2-catalog` memakai lebar penuh tanpa padding card ganda (konten 10px dari tepi), kartu sesi browser satu baris dengan tombol `ext-session-actions` mengisi seluruh sisi kanan kartu (di ≤384px aksi pindah baris penuh selebar kartu), gate/run/auto diringkas dengan target sentuh lega, tab platform bisa digeser horizontal, toolbar cari + filter + refresh satu baris, dan tiap tugas katalog menjadi kartu 3 baris tanpa label (aksi/ID/reward, target, sisa/status). Isi `#extTableBody` menjadi area gulir sendiri dengan tinggi terbatas `clamp(210px, 40dvh, 380px)` dan `overscroll-behavior: contain`, jadi halaman tidak memanjang mengikuti jumlah tugas sementara header, filter, tab, dan empty state tetap di tempat.

**Alat PR.Social (`/tools`, menu Alat):** menu baru untuk memantau halaman resmi `https://pr.social/tools` tanpa membuka browser. Snapshot diambil **read-only** dari endpoint cabinet resmi (`/api/cabinet/tools?z=<offset>`, fallback `/api/cabinet/surfing`) memakai sesi web PR.Social yang tersimpan, di-cache 45 detik di backend, dan bisa di-refresh manual (`GET /api/tools/snapshot?refresh=1`). Data yang ditampilkan mencakup antrean **Jelajah / PR Surf** (status, kunjungan hari ini, situs menunggu, batas per jam/hari, berikutnya, riwayat 14 hari), **Web Worker Telegram** (tugas tersedia, bagian reward, level & batas, rata-rata bayaran per aksi, akun tertaut, penghasilan), serta status **aplikasi Android** PR Worker & PR Surf beserta daftar **perangkat terhubung** (model/OS, versi app, status, terakhir terlihat, negara, penghasilan hari/minggu dari `surf_app.devices`). Halaman Alat menyinkronkan snapshot otomatis saat terbuka (poll read-only senyap ±12 detik; ±6 detik saat Auto aktif) dan fetch background Auto Alat ikut mengisi cache snapshot GUI, jadi antrean Jelajah, akun Web Worker, status aplikasi, dan perangkat terhubung ikut terbarui tanpa refresh manual. Semua angka/parsing memakai whitelist ketat: nomor telepon disamarkan (`••••1234`), email/username mentah, token, cookie, pesan, dan field sensitif lain tidak pernah dikembalikan ke frontend/log. Tautan hanya `http(s)`; `https://pr.social/tools` dan `https://pr.social/surf/view?z=<offset>` dibuka di tab baru.

Aksi yang tersedia hanya aksi akun Web Worker resmi (**jeda** `pause`, **lanjutkan** `resume`, **putuskan** `disconnect` → endpoint `withdraw`, **hapus** `remove`) dan hanya muncul jika backend mengizinkan (`can_stop`/`can_resume`/`can_disconnect`/`can_remove`). Setiap aksi selalu membuka dialog konfirmasi di UI dan endpoint `POST /api/tools/account-action` menolak request tanpa `confirm: true`; error server dipetakan ke pesan aman tanpa membocorkan detail mentah. **Yang tetap manual di situs/app resmi:** menjalankan kunjungan Jelajah/PR Surf di browser sendiri, menambah akun Telegram (login ponsel/2FA atau unggah sesi), dan memasang aplikasi Android. Menu ini tidak mencoba melewati pemeriksaan anti-bot atau verifikasi PR.Social, dan tidak menyimpan password/OTP/sesi Telegram.

**Otonomi Alat (`tools_auto`, sakelar Auto di hub Dashboard & hero Alat):** satu
loop background (`prsocial/tools_auto.py`) menghidupkan tiga bagian sekaligus —
(1) **Jelajah / PR Surf**: antrean resmi dipantau read-only dan halaman resmi
`https://pr.social/surf/view?z=<offset>` dibuka di browser default saat situs
berikutnya siap (`surf_auto_open`, jeda `surf_open_cooldown_seconds` anti-spam
tab, buka ulang hanya setelah antrean benar-benar maju atau jeda perpanjang);
kunjungan dan setiap check manusia **tetap dikerjakan pengguna**, tidak ada
otomasi/check yang dipalsukan. (2) **Web Worker Telegram**: kebijakan kecil
`worker_policy` me-resume akun `paused` yang bisa di-resume (`can_resume`)
setelah `worker_resume_after_seconds` lewat, memakai aksi akun resmi yang sama
(`perform_account_action`, confirm internal) dan mencatat event per akun; akun
`needs_login` hanya dilaporkan, tidak diperbaiki otomatis. (3) **Aplikasi
Android / PR Surf app**: monitor read-only (`app_monitor`) yang melaporkan
perubahan versi, aplikasi nonaktif, dan perangkat mencapai batas. Start wajib
`confirm: true` (`POST /api/tools/auto/start`), stop tanpa konfirmasi
(`POST /api/tools/auto/stop`), status read-only di `GET /api/tools/auto` dan
ikut terkirim di `/api/state` + snapshot Alat (`auto`). Semua event/state hanya
agregat aman (domain, jumlah, pesan pendek) — token, cookie, email, dan nomor
telepon tidak pernah masuk state/log.

**Penarikan / Wallet PR.Social (menu Penarikan):** halaman untuk memantau saldo dan menarik dana dari Wallet PR.Social lewat sesi web yang tersimpan. Snapshot diambil **read-only** dari endpoint cabinet resmi (`GET /api/cabinet/wallet` dan `GET /api/cabinet/wallet/list?type=pay`), di-cache 20 detik di backend dengan stale fallback, dan bisa di-refresh manual (`GET /api/wallet/snapshot?refresh=1`). UI memisahkan dengan jelas **total saldo** vs **bisa ditarik**, merinci dana yang ditahan (`card_locked`, `promo_locked`, `sw_held`, `fresh_hold` beserta rincian per hari/username tersamar), menampilkan gate penarikan (akun dibatasi, penarikan dijeda, email belum terverifikasi, cooldown, batas antrean `wait_max`, saldo bebas di bawah minimum), serta minimum/biaya per metode sesuai aturan resmi. Alamat payout, email, kode verifikasi, dan cookie **tidak pernah** dikembalikan mentah ke frontend/log — alamat disamarkan (`0xab12…cd34`, kartu `•••• 1234`) dan server membaca alamat tersimpan langsung dari Wallet PR.Social saat konfirmasi. Di layar ≤680px hero diringkas menjadi satu baris dengan ikon aksi dan metrik 5 kolom (≥380px; di bawahnya 2 baris), peringatan penarikan nyata dipangkas satu baris, form metode/nominal dua kolom, kisi saldo tertahan 4 kolom, baris alamat payout satu baris ringkas, serta riwayat penarikan menjadi kartu 3 baris (status/metode/nominal, alamat tersamar, waktu/TX) tanpa label tabel.

Aksi nyata hanya berjalan setelah dialog konfirmasi eksplisit dan backend menolak request tanpa `confirm: true`: penarikan (`POST /api/wallet/withdraw`) wajib memakai `confirm: true` + idempotency key 24 karakter (dipakai ulang saat retry form yang sama), dan perubahan alamat payout melalui endpoint resmi `POST /api/wallet/addresses` → bila PR.Social meminta verifikasi, kode 6 digit asli dikirim ke email akun dan dimasukkan lewat `POST /api/wallet/addresses/confirm` (batal via `/api/wallet/addresses/cancel`). Tidak ada endpoint OTP buatan, tidak ada bypass anti-bot/verifikasi, dan kode/alamat lengkap tidak disimpan di state maupun ditampilkan ulang. Error resmi (`WD_*`/`ADR_*`) dipetakan ke pesan aman.

Shortcut: `1`–`9` pindah menu (saat tidak mengetik; `8` = **Alat**, `9` = **Penarikan**), `/` fokus ke pencarian panduan di halaman Bantuan, `Esc` menutup picker/modal atau membersihkan pencarian.
Kontrol jendela: menutup jendela aplikasi atau klik **Keluar aplikasi** akan
menghentikan worker dan server GUI. Opsi CLI: `--web` (buka di browser default),
`--no-browser` (hanya serve + cetak URL), `--host`, `--port`, `--mode`.

### 🖥 TUI modern (`tui` — legacy, tetap tersedia)
TUI full-screen (rich) responsif: sidebar di terminal lebar, tab bar di terminal
sempit; semua tabel/form menyesuaikan ukuran dan scroll otomatis. Menu:

1. **Dashboard** — earnings (hari ini / sesi / all-time + progress goal), status
   3 mode live, live feed log, ringkasan akun & layanan.
2. **Akun Sosial** — daftar akun terhubung + status/check, `a` tambah & hubungkan
   akun (username atau URL profil, multi-platform otomatis), `u` lepas akun,
   `r` muat ulang, `↑/↓` pilih baris.
3. **Tugas** — daftar layanan tersedia + jumlah akun terhubung per platform;
   pilih baris lalu `a` untuk langsung membuka form link dengan platform terisi.
4. **Generate** — auto-registrasi akun PR.SOCIAL dari dalam TUI: form jumlah,
   mode email, prefix, referral, verifikasi IMAP opsional, browser Tampil/Headless,
   auto-claim API key. Cloudflare Turnstile ditangani otomatis lewat Playwright
   Chromium (mode *Tampil* disarankan agar challenge interaktif bisa diselesaikan);
   hasil + log tampil live. Token baru otomatis disimpan; tekan `t` untuk memakai
   token akun hasil generate sebagai token aktif.
5. **Bantuan** — panduan & daftar shortcut.

Navigasi: `←/→` / `Tab` pindah menu · `1–5` lompat menu · `q` quit (Esc menutup
form) · Dashboard: `p` pause/resume · `s` ganti strategi · `r` refresh service.
Tanpa `rich` → fallback ke mode log biasa.

### 🤖 Auto-registrasi akun PR.SOCIAL (`register`)
- Generate username unik (3–30 char, sesuai aturan situs) + password kuat + email
  otomatis (4 mode: **alias** plus addressing `kamu+prs001@gmail.com` dengan tag
  kustom via `email_plus_prefix`, **real** email asli `kamu@gmail.com` tanpa +tag
  untuk 1 akun, **domain** catch-all, atau **list** file email).
- Captcha Cloudflare Turnstile 3 strategi: **browser** (Playwright isi form asli —
  paling robust; kalau Turnstile minta interaksi tambah `--headed` lalu selesaikan
  di jendela browser), **api** (POST langsung `/api/auth/register` dengan cfToken),
  **manual** (kredensial dicetak, kamu daftar di browser sendiri).
- Opsional **verifikasi email via IMAP** otomatis (akun langsung withdrawal-ready).
- **Auto ambil API key** (setelah email terverifikasi): browser login ke akun baru,
  buka Developer area (`/worker/key`), klik tombol *Create API key* / baca key yang
  ada, lalu simpan `prsa_...` ke `registered_accounts.json` **dan** `config.json`
  (`api_token`). Terverifikasi live (23 Des 2026): `/worker/key` punya tombol
  self-service **Buat kunci** — `claim-key` mengkliknya dan token langsung
  tersimpan ke `config.json`. Bisa juga manual via `claim-key`. Sesi browser
  disimpan di `sessions/` (chmod 600) untuk reuse/polling. Fallback bila akun
  tidak menampilkan tombol tersebut: `--request-support` mengirim tiket Support
  topic *api_key* otomatis; key yang terbit belakangan diambil dengan
  `claim-key --username ... --wait 300`.
- Kode **referral** → komisi 10% dari task akun yang kamu referal.
- Hasil tersimpan di `registered_accounts.json` (chmod 600), crash-safe per akun.

### 🪄 Auto-daftar akun platform pihak ketiga (`platform_signup`)
Dijalankan dari **Generate Akun → Akun Platform** (mode default *Otomatis*):
- Engine Playwright Chromium (`prsocial/platform_signup.py`): adapter khusus untuk
  Instagram, TikTok, X, GitHub, Reddit, Pinterest, LinkedIn, Facebook, YouTube,
  Mastodon + Bluesky (AT Protocol API), dan heuristik generik untuk platform lain
  di katalog (deteksi field email/username/password/birthday/country, checkbox
  syarat, tombol submit, layar OTP, pesan error/sukses).
- **Browser otomasi**: Playwright Chromium bawaan dicoba pertama, lalu otomatis
  fallback ke browser sistem (**Brave**, Chromium, Google Chrome, Edge) memakai
  Playwright `executable_path` bila cache Chromium Playwright belum terpasang.
  Menjalankan `python3 -m prsocial` dengan Python sistem yang belum punya
  Playwright akan otomatis beralih ke `.venv/bin/python` proyek bila tersedia.
  Path browser yang dipakai dicatat di log auto daftar.
- **Verifikasi email IMAP** opsional: polling inbox alamat dasar, mencocokkan
  penerima/plus-alias akun, mengekstrak kode OTP 4–8 digit atau tautan verifikasi,
  lalu mengisi/membukanya otomatis. App password hanya disimpan di memori sesi.
- **CAPTCHA / challenge**: terdeteksi otomatis (Cloudflare Turnstile, hCaptcha,
  reCAPTCHA, challenge teks). Di mode **Tampil** (disarankan), engine menunggu
  kamu menyelesaikannya di jendela browser lalu lanjut otomatis; di mode headless
  diberi grace singkat lalu status `perlu tindakan` tanpa mengklaim sukses palsu.
- **Status jujur per akun**: `terdaftar` hanya bila ada sinyal sukses nyata
  (teks akun dibuat/email terverifikasi atau halaman akun non-signup), `perlu
  verifikasi` (sudah daftar tapi butuh OTP/klik manual), `perlu tindakan`
  (nomor HP/CAPTCHA/blokir anti-bot), `gagal`, `dibatalkan`. Job berjalan async
  di background; bisa dihentikan di tengah jalan dan diulang untuk akun yang
  belum terdaftar. Halaman "welcome" biasa pada URL signup tidak lagi dianggap
  akun terdaftar.
- **Batasan nyata**: platform yang mewajibkan verifikasi nomor HP/SMS (Telegram,
  WhatsApp, WeChat, Max, Threads) tidak bisa didaftarkan penuh tanpa HP; sebagian
  situs (mis. GitHub/X) memblokir atau membatasi pendaftaran otomatis — UI
  menampilkan dukungan per platform dan alasan kegagalannya.

### 👥 Multi-akun (`bulk-import`, `accounts`, `add-account`)
- Import massal dari file: baris `platform username`, `@handle`, atau URL profil —
  platform terdeteksi otomatis dari domain (tiktok/instagram/twitter/youtube/
  telegram/facebook/dll). Chunk otomatis ≤1000/panggilan API.
- Rotasi akun + strategi pilih service: **round_robin**, **highest_reward**
  (reward tertinggi = komisi paling cepat), **most_orders** (stok order terbanyak).
- Statistik **per akun** (task + earned) di sesi dan all-time.

### 💰 Komisi & kontrol
- **Goal harian** (`goal.daily_usd`): notifikasi Telegram saat tercapai, opsional
  auto-stop (`goal.action: "stop"`).
- **Notifikasi Telegram** per settlement di atas ambang (`notify.on_settle_above`).
- **Statistik persisten** (`state.json`): all-time + per hari UTC — pendapatan tidak
  hilang saat restart; perintah `stats`.
- Rate limit & pacing otomatis (throttle 55 req/menit, backoff `flood`/`empty`/429,
  TTL 600 detik, jeda `delay` per akun), status `on_check` Instagram ditangani.

## Requirements

- Python **3.8+** — core + GUI tanpa dependensi pip (stdlib murni).
- Opsional: `playwright` (auto-registrasi browser + jendela Chromium app-mode GUI),
  `rich` (TUI legacy) — install di virtualenv.
- Android/Termux: gunakan paket Termux `chromium` + `nodejs` + `python-playwright`
  (lihat bagian **Termux / Android** di bawah), bukan wheel Playwright PyPI.
- **API key** `prsa_...` — login ke akun, lalu klik **Buat kunci** di
  https://pr.social/worker/key (self-service, terverifikasi live) atau otomatis
  dengan `python3 -m prsocial claim-key --all --headed`; fallback lewat tiket
  Support topik *API key*: https://pr.social/support?do=new&topic=api_key&for=worker

## Cara pakai cepat

```bash
cd auto-pr-social
python3 -m venv .venv && source .venv/bin/activate   # di Debian/Ubuntu wajib (PEP 668)
pip install -r requirements.txt                      # rich + playwright
playwright install chromium                          # browser untuk registrasi (captcha=browser)
cp config.example.json config.json                   # isi api_token (atau export PR_SOCIAL_API_TOKEN=prsa_...)

python3 -m prsocial health               # cek API hidup
python3 -m prsocial test                 # smoke test
python3 -m prsocial register --count 5 --captcha browser --headed --verify imap \
    --email-mode alias --email-base kamu@gmail.com --email-tag prs \
    --ref KODEREFERRALMU   # daftar + verifikasi + ambil API key otomatis
python3 -m prsocial register --count 1 --email-mode real --email-base kamu@gmail.com   # email asli, 1 akun
python3 -m prsocial claim-key --all --headed         # ambil/ poll API key utk akun yg belum punya
# Turnstile minta centang "I am not a robot" / interaksi? --headed wajib di situs live
python3 -m prsocial bulk-import --file akun.txt --platform tiktok   # link akun sosial
python3 -m prsocial gui                  # buka GUI desktop modern (jendela Chromium app-mode)
python3 -m prsocial                      # sama dengan 'gui' (default)
python3 -m prsocial gui --web            # buka di browser default
python3 -m prsocial gui --no-browser     # hanya serve, cetak URL (untuk remote/SSH)
python3 -m prsocial tui                  # TUI terminal legacy (butuh rich)
python3 -m prsocial run --mode all       # headless (mode dari config)
python3 -m prsocial stats                # statistik persisten
```

> **Error `externally-managed-environment` saat `pip install`?** Itu proteksi PEP 668
> Debian/Ubuntu 23.04+. Jangan pakai `--break-system-packages`; cukup aktifkan venv
> seperti di atas (`python3 -m venv .venv && source .venv/bin/activate`), lalu jalankan
> `pip install -r requirements.txt && playwright install chromium`. Folder `.venv`
> sudah di-gitignore.

Format `akun.txt` untuk bulk-import:

```
# platform + username
tiktok   akun_saya
instagram @akun_ig
# atau URL — platform terdeteksi otomatis
https://www.tiktok.com/@akun3
https://x.com/akun4
# username telanjang pakai --platform tiktok
akun5
```

## Termux / Android

Web UI + core berjalan native di Termux (tanpa root/proot). Browser otomatis
(Playwright) juga bisa memakai **paket Termux** `python-playwright` + `chromium`
+ `nodejs`; binary Chromium/Node glibc bawaan Playwright tidak dipakai.

```bash
# Di Termux (F-Droid/GitHub build, bukan Play Store yang usang)
pkg install git python
cd ~/auto-pr-social
bash scripts/termux-install.sh            # default ikut memasang x11-repo, chromium, nodejs, python-playwright
# lebih ringan tanpa browser otomatis:
# TERMUX_INSTALL_BROWSER=0 bash scripts/termux-install.sh

bash scripts/termux-start.sh              # server di 127.0.0.1:8765 + termux-open-url
# atau: HOST=0.0.0.0 PORT=8765 bash scripts/termux-start.sh --no-browser
```

- **Akses dari HP:** buka URL di Chrome Android, lalu menu ⋮ → **Add to Home
  screen**. Web UI sudah punya `manifest.webmanifest` + service worker ringan
  (API `/api/*` selalu live, tidak di-cache).
- **Keamanan:** default bind `127.0.0.1` dan GUI tidak punya login. Jangan buka
  `0.0.0.0` di Wi-Fi publik; gunakan Tailscale/SSH tunnel atau jaringan tepercaya.
- **Sesi:** `PR.Social`: salin file storage-state dari PC lalu
  `bash scripts/termux-import-session.sh /path/ke/session.json` (disimpan `0600`).
  **Instagram / Worker Web (X, GitHub, TikTok, Telegram):** buka GUI →
  **Import Cookie IG** / **Import sesi browser** dan tempel JSON cookie/storage
  state dari browser biasa; tidak perlu login ulang di Termux.
- **Aksi Instagram nyata & Worker Web live:** dengan paket Termux di atas,
  `pkg install python-playwright chromium nodejs` menyediakan driver Playwright
  yang memakai Node + Chromium Termux. `_launch_browser()` otomatis mendeteksi
  Termux, memilih `$PREFIX/bin/chromium-browser` (atau `chromium`), memakai flag
  `--no-sandbox --disable-dev-shm-usage --disable-gpu`, dan mengatur
  `PLAYWRIGHT_NODEJS_PATH` + `PLAYWRIGHT_BROWSERS_PATH=0`. Mode headless
  (`executor.instagram.headless=true`, `external.live_headless=true`) adalah
  default yang disarankan. Login browser *tampil* (`--headed` /
  `external.session` connect) butuh layar X seperti **termux-x11** atau VNC.
- **Batas:** tetap tidak melewati verifikasi/anti-bot PR.Social atau platform
  lain; PR Surf dan tambah akun Telegram tetap manual di situs/app resmi.
  Playwright + Chromium cukup berat (RAM/storage) dan proses background bisa
  dibunuh Android; `scripts/termux-start.sh` mengaktifkan `termux-wake-lock`
  dan sebaiknya matikan optimasi baterai untuk Termux. Beberapa perangkat
  mungkin butuh `pkg install x11-repo` diulang bila repo baru belum tersinkron.

## Perintah

| Perintah | Fungsi |
|---|---|
| `gui [--mode M] [--host H] [--port P] [--web] [--no-browser]` | **default** — GUI desktop modern + worker (jendela Chromium app-mode / browser / serve saja) |
| `tui [--mode M]` | TUI terminal legacy + worker (butuh `rich`) |
| `run [--mode M] [--strategy S] [--once]` | worker headless |
| `register [--count N] [--ref KODE] [--captcha browser\|api\|manual] [--verify imap\|none] [--headed] [--claim-key\|--no-claim-key] [--request-support] [--dry-run]` | auto-registrasi akun + verifikasi + ambil API key |
| `claim-key (--username U \| --all \| --email E --password P) [--headed] [--request-support] [--wait S]` | login ke akun terdaftar, ambil & simpan API key ke config |
| `bulk-import --file F [--platform P]` | import & link akun sosial massal |
| `accounts [--platform P] [--status S]` | akun ter-link + verdict check |
| `add-account --platform P --usernames a,b,c` | link akun (satu platform) |
| `unlink-account --platform P --usernames a,b` | unlink akun |
| `services` | semua service (id, platform, action, reward, available, delay) |
| `confirm [--usernames …] [--post] [--fresh]` | status konfirmasi akun Instagram |
| `limits [--usernames …]` | pace limit like/follow Instagram |
| `ig-login --username U [--timeout S]` | login Instagram sekali di browser, simpan sesi untuk executor asli |
| `ig-import [--username U] [--file F] [--session-dir D] [--no-verify] [--no-link] [--json]` | import cookie Instagram (Playwright/exporter/extension/header/Netscape) → sesi 0600 + verifikasi login + `/accounts/add` + `single.accounts` |
| `stats` | statistik persisten (all-time + hari ini, termasuk on_check) |
| `tasks [--limit N] [--status S]` | ledger tugas lokal: order diambil + status jujur (assigned/on_check/settled/ignored/failed) |
| `health` / `test` | cek API / smoke test |

Mode: `batch` (`/getOrders`+`/report`), `single` (`/getOrder`+`/check`), `traffic`
(`/traffic/*`), `all` (ketiganya bersamaan, thread terpisah dengan satu client
rate-limited).

### Catatan jujur: keterbatasan API & executor

- **Executor `auto` tidak menjalankan aksi sosial.** `AutoAckExecutor` hanya
  mencatat & melaporkan order; tidak ada like/follow Instagram yang benar-benar
  dilakukan. PR.Social baru membayar setelah check platform melihat aksinya,
  jadi laporan mode auto berstatus `on_check` dan dibayar `$0.00`. Worker
  sekarang mencatat `on_check` sebagai pending, **bukan** settled/earnings.
- **Konfirmasi akun Instagram wajib.** `GET /accounts/confirm` menunjukkan state
  per akun (`none/checking/waiting/failed/confirmed`). Error
  `account_not_confirmed` berarti like pertama belum terverifikasi; worker
  mengambil status confirm (throttled) dan menjelaskannya di log. Untuk
  benar-benar menghasilkan, dibutuhkan executor yang login ke akun Instagram
  dan melakukan like/follow sungguhan (lihat bagian *Extend*).
- **Traffic sering terkunci.** Bila API key hanya diizinkan untuk Instagram,
  endpoint `/traffic/*` mengembalikan `platform_not_allowed` dengan daftar
  `platforms` yang diizinkan. Worker menampilkan satu peringatan jelas lalu
  melewati mode traffic selama 600 detik (tidak spam error tiap siklus).
  Mengaktifkan akses traffic harus lewat PR.Social Support — tidak bisa dari
  sisi aplikasi.
- **Tugas API vs profil web.** Tugas API key tampil di `/worker/accounts` dan
  `/worker/history` (setelah key dipaste di halaman `/worker`), sedangkan
  `/my-tasks` dan `/profile` adalah area akun profil web yang terpisah.

## Konfigurasi (`config.json`)

Kunci penting (contoh lengkap di `config.example.json`):

```jsonc
{
  "api_token": "prsa_...",            // atau env PR_SOCIAL_API_TOKEN
  "state_file": "state.json",         // statistik persisten
  "accounts": { "disabled": [] },     // username worker off (diatur dari GUI → Akun Sosial)
  "batch": { "strategy": "highest_reward", "count": 25, "service_ids": [], "exclude_platforms": [] },
  "single": { "enabled": true, "accounts": [], "explicit_selection": false }, // eksplisit true = pakai daftar akun terpilih saja
  "goal":  { "daily_usd": 2.0, "action": "notify" },        // 0 = tanpa goal
  "registration": {
    "count": 5, "email_mode": "alias", "email_base": "kamu@gmail.com",
    "email_plus_prefix": "prs",
    "referral_code": "KODEMU", "captcha": "browser", "verify": "imap",
    "imap": { "host": "imap.gmail.com", "user": "kamu@gmail.com", "password": "app-password" },
    "claim_api_key": true,              // auto ambil API key setelah terverifikasi
    "claim_request_support": false,     // true = kirim tiket Support api_key otomatis
    "claim_overwrite_config": false,    // true = timpa api_token lama di config.json
    "platform_output": "generated_platform_accounts.json", // bundel kredensial platform (0600)
    "session_dir": "sessions"
  },
  "notify": { "telegram": { "enabled": true, "bot_token": "123:ABC", "chat_id": "123" },
              "on_settle_above": 0.05 },
  "prsocial_scrape": { "enabled": true, "interval_seconds": 60, "timeout_seconds": 40 },
  "tools_auto": {                                  // otonomi Alat PR.Social (lihat menu Alat)
    "surf_auto_open": true, "surf_poll_seconds": 30, "surf_open_cooldown_seconds": 25,
    "worker_policy": true, "worker_poll_seconds": 120, "worker_resume_after_seconds": 300,
    "app_monitor": true, "app_poll_seconds": 300
  },
  "gui": { "feed_lines": 200 },
  "tui": { "refresh_per_second": 4, "feed_lines": 12 }
}
```

Catatan: untuk Gmail pakai **App Password** (bukan password akun) di `registration.imap.password`.

## Arsitektur

```
prsocial/
├── api.py         # HTTP client: throttle global, retry 429/5xx, ApiError utk business error
├── config.py      # config.json + env override, deep merge default
├── stats.py       # Stats (sesi) + Store (persisten: all-time, per hari, task ledger)
├── notify.py      # Notifier Telegram (fire-and-forget, tidak pernah crash worker)
├── accounts.py    # parse file akun + deteksi platform + bulk link /accounts/add
├── register.py    # auto-registrasi: kredensial, captcha browser/api/manual, verifikasi IMAP
├── executors.py   # AutoAckExecutor, ManualExecutor, TrafficDeliverer, build_executor
├── instagram_executor.py # executor IG asli: Playwright + sesi login (`ig-login`)
├── cookie_import.py # import cookie Instagram + verifikasi + auto-link PR.Social
├── worker.py      # loop batch/single/traffic + strategi + pause + goal + mode tracking
├── platforms.py   # katalog 103 platform PR.Social + alias/domain deteksi + metadata brand
├── accountgen.py  # generator bundel kredensial platform (username/email/password, chmod 600)
├── platform_signup.py # auto-daftar platform: Playwright + adapter + IMAP OTP + captcha/stop
├── prsocial_scrape.py # scrape read-only angka resmi Worker PR.Social (Playwright + fallback Cabinet API)
├── prsocial_tools.py  # snapshot read-only PR.Social /tools + aksi akun Web Worker terkonfirmasi (whitelist ketat)
├── tools_auto.py      # otonomi Alat: buka PR Surf resmi, kebijakan resume akun Web Worker, monitor aplikasi
├── prsocial_wallet.py # snapshot read-only Wallet PR.Social + penarikan/alamat payout terkonfirmasi (masking ketat)
├── gui.py         # backend GUI: FeedHandler, GuiBackend, HTTP server, live platform sync, launcher
├── web/           # SPA GUI: index.html, app.css, app.js + platforms.js (ikon katalog, tanpa dependensi)
├── tui.py         # TUI legacy: FeedHandler, TuiApp, key listener, run_tui
└── cli.py         # argparse: semua perintah di atas (default: gui)
```

## Executor Instagram asli (like/follow sungguhan)

Agar worker benar-benar melakukan like/follow (bukan sekadar melapor), pakai
executor `instagram` yang menjalankan browser Playwright dengan sesi login
Instagram milikmu:

```bash
# 1) Login sekali di jendela browser yang terbuka (selesaikan 2FA/checkpoint).
#    Password tidak disimpan; hanya cookie sesi ke sessions/instagram_akuncontoh.json (0600).
python3 -m prsocial ig-login --username akuncontoh

# 2) Set executor.mode = "instagram" di config.json:
#    "executor": {"mode": "instagram", "instagram": {"headless": true}}

# 3) Jalankan ulang worker/GUI, lalu cek konfirmasi & tugas:
python3 -m prsocial confirm --usernames akuncontoh
python3 -m prsocial tasks
python3 -m prsocial gui
```

### Perbarui cookie saat sesi kedaluwarsa (semua lewat GUI)

Instagram **tidak bisa memperpanjang `sessionid` yang sudah ditolak tanpa
login ulang**; aplikasi tidak menyimpan password sehingga tidak ada refresh
cookie diam-diam. Yang terjadi saat sesi kedaluwarsa:

1. Worker mendeteksi sesi kedaluwarsa/ditolak/ditahan (login/challenge wall
   atau `"Confirm you're human"`) di mode **single maupun batch**, **me-ignore
   order** (tidak melaporkan sukses palsu), lalu **menjeda akun itu otomatis**
   (`mark_session_issue`, tercatat di `session_issues`). Di mode batch, akun
   yang dijeda langsung dilewati untuk order berikutnya tanpa membuka browser.
   Semua detail task dan log menyebut alasan yang jelas (mis. `sesi Instagram
   @akun ditahan Instagram (verifikasi manusia) — selesaikan verifikasi lalu
   Perbarui Cookie di GUI → Akun Sosial (order dilepas)`).
2. Dashboard & **Akun Sosial** menampilkan peringatan sesi beserta tombol
   **Perbarui @akun** dan **Import @akun**.
3. **Notifikasi otomatis + dot Diagnosa:** begitu `session_issues` muncul di
   polling `/api/state`, GUI otomatis membuka popup **Notifikasi Worker**
   ("Sesi Instagram ditahan" untuk verifikasi manusia / "Sesi Instagram
   ditolak" untuk sesi tidak valid/kedaluwarsa) berisi username, alasan lengkap,
   tombol **Perbarui Cookie** & **Import Cookie** per akun, tombol **Lihat
   Diagnosa** dan **Buka Akun Sosial**, plus toast error di kanan bawah. Tombol
   **Diagnosa** di topbar langsung menyala dot merah dan tooltip menyebut sesi
   yang perlu diperbaiki. Popup hanya muncul sekali per kejadian (disimpan di
   `localStorage`), muncul lagi bila ada kejadian baru, dan otomatis menutup
   bila sesi sudah diperbaiki (cookie diimpor/diperbarui → `clear_session_issue`
   → worker melanjutkan akun).

Dua cara memperbaiki dari GUI (tanpa terminal):

- **Perbarui Cookie** — membuka jendela browser Instagram (Playwright headed).
  Login manual sebagai akun yang sama; setelah login terdeteksi, aplikasi
  memverifikasi username, menyimpan cookie terbaru ke
  `sessions/instagram_<akun>.json` (0600), menautkan ulang ke PR.Social, dan
  menghapus status jeda sehingga worker **otomatis melanjutkan akun** pada
  siklus berikutnya. Password tidak disimpan. Login sebagai akun lain ditolak.
  Tombol **Batalkan login** menutup browser tanpa mengubah file sesi lama.
- **Import Cookie IG** — kalau sudah login di browser lain, ekspor cookie
  (Playwright/Cookie-Editor/EditThisCookie/exporter/header/Netscape) lalu
  impor. Sesi lama yang ditolak saat verifikasi headless tidak ditimpa.

### Import cookie Instagram (tanpa login ulang di aplikasi)

Kalau kamu sudah login ke akun Instagram di browser biasa, ekspor cookie-nya
lalu impor lewat GUI (**Akun Sosial → Import Cookie IG**) atau CLI:

```bash
# Format ekspor Playwright / Cookie-Editor / EditThisCookie / header / Netscape
python3 -m prsocial ig-import --username nama_akun --file cookies.json

# File exporter {accounts:[{service:"Instagram", account, cookies:[...]}]}
# boleh berisi beberapa akun sekaligus (username opsional / untuk filter)
python3 -m prsocial ig-import --file instagram_accounts.json

# Hanya simpan sesi ke folder lain tanpa verifikasi / tanpa tautkan
python3 -m prsocial ig-import --username nama_akun --file cookies.json --no-verify --no-link --session-dir /tmp/sesi
```

Yang dilakukan `ig-import`:
- Mendukung format Playwright `{"cookies":[...]}`, array cookie ekstensi
  (Cookie-Editor/EditThisCookie), exporter `{"accounts":[...]}`, header
  `name=value; ...`, dan Netscape `cookies.txt`.
- Wajib ada cookie `sessionid`; nilai cookie **tidak pernah** dicetak, ditulis
  ke log, atau dikembalikan dalam laporan.
- Cookie dinormalisasi dan disimpan ke `sessions/instagram_<akun>.json` dengan
  izin `0600`.
- Secara default membuka browser headless untuk memeriksa bahwa sesi benar-benar
  login sebagai username tersebut (cookie kedaluwarsa / milik akun lain
  ditolak, file tidak disimpan). `--no-verify` melewati pemeriksaan ini.
- Memanggil `POST /accounts/add` untuk menautkan akun ke API key PR.Social,
  lalu menambahkan username ke `single.accounts` di `config.json`. Hasil
  `on_site` / `taken` / `invalid` dilaporkan apa adanya.
- Jika akun sudah dipakai worker sebelumnya, file sesi baru otomatis dimuat
  ulang oleh executor (berdasarkan perubahan mtime file); restart worker/GUI
  tidak diperlukan, tetapi sebaiknya pause worker saat import ulang akun yang
  sedang aktif.
- Akun baru tetap perlu **konfirmasi like pertama** di PR.Social; state
  konfirmasi (`none/checking/waiting/failed/confirmed`) dilaporkan di hasil
  import dan dashboard.

Cara kerja executor (`prsocial/instagram_executor.py`):
- Membuka URL target dengan sesi `sessions/instagram_<akun>.json`.
- Untuk `like`: mencari tombol Like/Suka, klik, lalu menunggu label berubah
  menjadi Unlike/Batal Suka sebagai bukti aksi benar-benar terjadi.
- Untuk `follow`: mencari tombol Follow/Ikuti di profil, klik, lalu menunggu
  label berubah menjadi Following/Mengikuti/Requested.
- **Popup/overlay Instagram (mis. "Not now") tidak langsung menggagalkan
  order.** Sebelum klik, executor menutup popup/dialog yang menghalangi
  pointer event (tombol dismiss seperti `Not now`, `Later`, `Close`, cookie
  consent) lewat `_dismiss_overlays()`; jika klik Playwright tetap terhalang,
  klik Like/Follow dicoba ulang hingga 3× (`click_timeout` 5 detik per
  percobaan) dan sebagai upaya terakhir klik dilakukan lewat DOM. Setiap
  penutupan popup dan percobaan ulang dicatat di log
  (`[instagram] popup/overlay Instagram ditutup: 'not now'`, dst.). Order baru
  dilepas (`/ignore`) jika setelah semua percobaan aksi tetap tidak
  terverifikasi di DOM; tidak ada laporan sukses palsu.
- Jika sesi belum ada/kedaluwarsa atau ditolak (dikonfirmasi dengan probe
  halaman utama), `execute()` melempar `InstagramAuthError`; worker me-*ignore*
  order, menjeda akun, dan menampilkan tombol perbaikan di GUI. Jika login wall
  hanya muncul untuk target tertentu (sesi masih hidup), order itu dilewati
  tanpa menjeda akun. Tombol tidak ditemukan / perubahan tidak terkonfirmasi di
  DOM → `execute()` mengembalikan `False` dan **tidak** melaporkan sukses palsu.
- **Target mati/privat dari PR.Social:** URL order berasal dari PR.Social dan
  sebagian memang sudah dihapus/tidak tersedia atau privat. Executor
  mengklasifikasikan kegagalan (`profile_unavailable`, `post_unavailable`,
  `private_profile`, `login_wall`, `button_not_found`, `click_failed`,
  `not_verified`) dan menulis log yang jelas, mis.
  `target Follow dilewati — akun/postingan sudah tidak tersedia di Instagram
  [profile_unavailable] — order dilepas: <url>`; detail task di GUI juga
  menyebut alasannya (bukan lagi "eksekusi gagal/dilepas").
- **Cooldown target mati** (default 30 menit, atur
  `executor.instagram.target_cooldown_seconds` di `config.json`; `0` = off):
  URL yang sudah pasti `profile_unavailable`/`post_unavailable`/`private_profile`
  tidak dibuka ulang oleh akun mana pun selama cooldown — order berikutnya
  dengan URL sama langsung dilepas tanpa memulai browser
  (`lewati <url> — ... (cooldown 30m) — order dilepas`), sehingga lebih hemat
  waktu dan tidak membanjiri Instagram. Kegagalan sementara (tombol tidak
  ditemukan, klik gagal, tidak terverifikasi) tidak di-cooldown.
- Setelah like pertama benar-benar terlihat oleh PR.Social, state konfirmasi
  `@akuncontoh` berubah dari `none/checking` menjadi `confirmed`, dan order
  berikutnya bisa dibayar sesuai pace limit (like/jam dan like/hari).
- Bila Instagram menampilkan challenge/UI berubah, coba
  `"headless": false` untuk melihat browser dan baca log `[instagram]`.
  Selector ada di `instagram_executor.py` dan mudah diperbarui bila UI IG
  berubah. Hapus file sesi untuk logout/revoke.

## Extend: executor platform asli

Executor default mode `auto` hanya mencatat lalu meng-ack order — **tidak**
melakukan like/follow sungguhan, sehingga PR.Social membayar `$0.00` dan akun
tidak kunjung `confirmed`. Executor `instagram` sudah tersedia untuk Instagram;
untuk platform lain subclass `BaseExecutor` dan daftarkan di `build_executor()`:

```python
from prsocial.executors import BaseExecutor

class InstagramExecutor(BaseExecutor):
    name = "instagram"
    def __init__(self):
        from instagrapi import Client  # pip install instagrapi
        self.ig = Client()
        # self.ig.login(...) — kredensial di env, bukan di config.json

    def execute(self, order, service):
        url = order["url"]          # like post / follow akun (parse dari url)
        return True
```

Mode traffic: ganti `TrafficDeliverer.fetch_fn` dengan Playwright headless untuk
kunjungan yang lebih realistis.

## Catatan aturan platform

- **Multi-akun**: FAQ situs menyebut "beberapa akun satu orang" sebagai pelanggaran
  berat — pakai fitur register/bulk-import untuk fleet yang memang terpisah
  (mis. per klien/niche) dan patuh aturan mainnya.
- Like/follow Instagram dibayar setelah check platform melihat aksi (`on_check`);
  earnings ditahan 24–48 jam sebelum withdraw (mekanisme resmi).
- Alternatif resmi lain: **PR Worker Telegram** (app Android resmi, Tools section)
  dan **Surfing** (tool situs untuk kunjungan berbayar).
