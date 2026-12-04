"""Server-side texts: digest labels and Telegram command replies.
The web panel has its own translations in web/static/i18n/. To add a language, add a block
here and a file there."""

import re

LANGUAGES = {"en": "English", "ru": "Русский", "uk": "Українська", "de": "Deutsch",
             "pl": "Polski", "fr": "Français", "es": "Español", "it": "Italiano", "pt": "Português",
             "nl": "Nederlands", "tr": "Türkçe", "cs": "Čeština", "id": "Bahasa Indonesia",
             "ja": "日本語", "zh": "简体中文", "ko": "한국어", "hi": "हिन्दी"}
AI_LANGUAGE = {"en": "English", "ru": "Russian", "uk": "Ukrainian", "de": "German",
               "pl": "Polish", "fr": "French", "es": "Spanish", "it": "Italian",
               "pt": "Brazilian Portuguese", "nl": "Dutch", "tr": "Turkish", "cs": "Czech",
               "id": "Indonesian", "ja": "Japanese", "zh": "Simplified Chinese", "ko": "Korean",
               "hi": "Hindi"}  # language name given to the AI model

TEXTS = {
    "en": {
        "sources": "{n} sources", "messages": "{n} messages", "most": "Most discussed",
        "nothing": "Nothing important {period}.",
        "p_min": "in the last {n} min", "p_hour": "in the last hour", "p_hours": "in the last {n} h",
        "p_day": "in the last day", "p_days": "in the last {n} days",
        "p_week": "in the last week", "p_weeks": "in the last {n} weeks",
        # commands
        "help": ("Sift commands:\n/list — your digests\n/now 1 — send digest #1 now\n"
                 "/pause 1 | /pause all — pause\n/resume 1 | /resume all — resume\n"
                 "/status — collection status\n/panel — control panel address"),
        "no_digests": "No digests yet — create one in the panel (/panel).",
        "next": "next", "sources_short": "sources", "not_found": "Digest not found. /list shows all.",
        "building": "Building “{name}”…", "not_sent": "Not sent: {error}",
        "enabled": "Enabled: ", "paused": "Paused: ", "nothing_word": "nothing",
        "status": ("Tracked chats: {tracked}\nMessages in 24 h: {m24}\nLast collection: {last}\n"
                   "Digests sent: {sent}"),
        "never": "not yet",
        "panel": "Panel: {url}\n(opens on the computer where the program runs)",
        "every": "every {x}",
    },
    "ru": {
        "sources": "{n} ист.", "messages": "{n} сообщ.", "most": "Самое обсуждаемое",
        "nothing": "{period} ничего важного не нашлось.",
        "p_min": "за {n} мин", "p_hour": "за час", "p_hours": "за {n} ч",
        "p_day": "за сутки", "p_days": "за {n} дн.",
        "p_week": "за неделю", "p_weeks": "за {n} нед.",
        "help": ("Команды Sift:\n/list — ваши дайджесты\n/now 1 — прислать дайджест №1 сейчас\n"
                 "/pause 1 | /pause all — приостановить\n/resume 1 | /resume all — включить\n"
                 "/status — состояние сбора\n/panel — адрес панели"),
        "no_digests": "Дайджестов пока нет — создайте в панели (/panel).",
        "next": "следующий", "sources_short": "источников",
        "not_found": "Не нашёл такой дайджест. /list — список.",
        "building": "Собираю «{name}»…", "not_sent": "Не отправилось: {error}",
        "enabled": "Включено: ", "paused": "На паузе: ", "nothing_word": "ничего",
        "status": ("Отслеживается чатов: {tracked}\nСообщений за сутки: {m24}\n"
                   "Последний сбор: {last}\nОтправлено дайджестов: {sent}"),
        "never": "ещё не было",
        "panel": "Панель: {url}\n(открывается на компьютере, где запущена программа)",
        "every": "каждые {x}",
    },
    "uk": {
        "sources": "{n} дж.", "messages": "{n} повід.", "most": "Найобговорюваніше",
        "nothing": "{period} нічого важливого не знайшлося.",
        "p_min": "за {n} хв", "p_hour": "за годину", "p_hours": "за {n} год",
        "p_day": "за добу", "p_days": "за {n} дн.", "p_week": "за тиждень", "p_weeks": "за {n} тиж.",
        "help": ("Команди Sift:\n/list — ваші дайджести\n/now 1 — надіслати дайджест №1 зараз\n"
                 "/pause 1 | /pause all — призупинити\n/resume 1 | /resume all — увімкнути\n"
                 "/status — стан збору\n/panel — адреса панелі"),
        "no_digests": "Дайджестів поки немає — створіть у панелі (/panel).",
        "next": "наступний", "sources_short": "джерел",
        "not_found": "Не знайшов такий дайджест. /list — список.",
        "building": "Збираю «{name}»…", "not_sent": "Не надіслано: {error}",
        "enabled": "Увімкнено: ", "paused": "Призупинено: ", "nothing_word": "нічого",
        "status": ("Відстежується чатів: {tracked}\nПовідомлень за добу: {m24}\n"
                   "Останній збір: {last}\nНадіслано дайджестів: {sent}"),
        "never": "ще не було",
        "panel": "Панель: {url}\n(відкривається на комп'ютері, де запущена програма)",
        "every": "кожні {x}",
    },
    "de": {
        "sources": "{n} Quellen", "messages": "{n} Nachrichten", "most": "Am meisten diskutiert",
        "nothing": "{period} nichts Wichtiges.",
        "p_min": "in den letzten {n} Min.", "p_hour": "in der letzten Stunde", "p_hours": "in den letzten {n} Std.",
        "p_day": "am letzten Tag", "p_days": "in den letzten {n} Tagen",
        "p_week": "in der letzten Woche", "p_weeks": "in den letzten {n} Wochen",
        "help": ("Sift-Befehle:\n/list — deine Digests\n/now 1 — Digest Nr. 1 jetzt senden\n"
                 "/pause 1 | /pause all — pausieren\n/resume 1 | /resume all — fortsetzen\n"
                 "/status — Stand der Sammlung\n/panel — Adresse des Panels"),
        "no_digests": "Noch keine Digests — erstelle einen im Panel (/panel).",
        "next": "nächster", "sources_short": "Quellen",
        "not_found": "Digest nicht gefunden. /list zeigt alle.",
        "building": "„{name}“ wird erstellt…", "not_sent": "Nicht gesendet: {error}",
        "enabled": "Aktiviert: ", "paused": "Pausiert: ", "nothing_word": "nichts",
        "status": ("Beobachtete Chats: {tracked}\nNachrichten in 24 h: {m24}\nLetzte Abfrage: {last}\n"
                   "Gesendete Digests: {sent}"),
        "never": "noch nicht",
        "panel": "Panel: {url}\n(öffnet sich auf dem Computer, auf dem das Programm läuft)",
        "every": "alle {x}",
    },
    "pl": {
        "sources": "{n} źr.", "messages": "{n} wiad.", "most": "Najczęściej omawiane",
        "nothing": "Nic ważnego {period}.",
        "p_min": "z ostatnich {n} min", "p_hour": "z ostatniej godziny", "p_hours": "z ostatnich {n} h",
        "p_day": "z ostatniej doby", "p_days": "z ostatnich {n} dni",
        "p_week": "z ostatniego tygodnia", "p_weeks": "z ostatnich {n} tygodni",
        "help": ("Komendy Sift:\n/list — twoje digesty\n/now 1 — wyślij digest nr 1 teraz\n"
                 "/pause 1 | /pause all — wstrzymaj\n/resume 1 | /resume all — wznów\n"
                 "/status — stan zbierania\n/panel — adres panelu"),
        "no_digests": "Nie ma jeszcze digestów — utwórz je w panelu (/panel).",
        "next": "następny", "sources_short": "źródła",
        "not_found": "Nie znaleziono takiego digestu. /list pokazuje wszystkie.",
        "building": "Tworzę „{name}”…", "not_sent": "Nie wysłano: {error}",
        "enabled": "Włączono: ", "paused": "Wstrzymano: ", "nothing_word": "nic",
        "status": ("Śledzone czaty: {tracked}\nWiadomości w 24 h: {m24}\nOstatnie zbieranie: {last}\n"
                   "Wysłane digesty: {sent}"),
        "never": "jeszcze nie",
        "panel": "Panel: {url}\n(otwiera się na komputerze, na którym działa program)",
        "every": "co {x}",
    },
    "fr": {
        "sources": "{n} sources", "messages": "{n} messages", "most": "Les plus discutés",
        "nothing": "Rien d'important {period}.",
        "p_min": "sur les {n} dernières min", "p_hour": "sur la dernière heure", "p_hours": "sur les {n} dernières heures",
        "p_day": "sur les dernières 24 h", "p_days": "sur les {n} derniers jours",
        "p_week": "sur la dernière semaine", "p_weeks": "sur les {n} dernières semaines",
        "help": ("Commandes Sift :\n/list — vos digests\n/now 1 — envoyer le digest n° 1 maintenant\n"
                 "/pause 1 | /pause all — mettre en pause\n/resume 1 | /resume all — réactiver\n"
                 "/status — état de la collecte\n/panel — adresse du panneau"),
        "no_digests": "Pas encore de digest — créez-en un dans le panneau (/panel).",
        "next": "prochain", "sources_short": "sources",
        "not_found": "Digest introuvable. /list les affiche tous.",
        "building": "Préparation de « {name} »…", "not_sent": "Non envoyé : {error}",
        "enabled": "Activé : ", "paused": "En pause : ", "nothing_word": "rien",
        "status": ("Chats suivis : {tracked}\nMessages en 24 h : {m24}\nDernière collecte : {last}\n"
                   "Digests envoyés : {sent}"),
        "never": "pas encore",
        "panel": "Panneau : {url}\n(s'ouvre sur l'ordinateur où le programme fonctionne)",
        "every": "toutes les {x}",
    },
    "es": {
        "sources": "{n} fuentes", "messages": "{n} mensajes", "most": "Lo más comentado",
        "nothing": "Nada importante {period}.",
        "p_min": "en los últimos {n} min", "p_hour": "en la última hora", "p_hours": "en las últimas {n} h",
        "p_day": "en el último día", "p_days": "en los últimos {n} días",
        "p_week": "en la última semana", "p_weeks": "en las últimas {n} semanas",
        "help": ("Comandos de Sift:\n/list — tus resúmenes\n/now 1 — enviar el resumen n.º 1 ahora\n"
                 "/pause 1 | /pause all — pausar\n/resume 1 | /resume all — reanudar\n"
                 "/status — estado de la recogida\n/panel — dirección del panel"),
        "no_digests": "Aún no hay resúmenes — crea uno en el panel (/panel).",
        "next": "siguiente", "sources_short": "fuentes",
        "not_found": "No encontré ese resumen. /list los muestra todos.",
        "building": "Preparando «{name}»…", "not_sent": "No enviado: {error}",
        "enabled": "Activado: ", "paused": "En pausa: ", "nothing_word": "nada",
        "status": ("Chats seguidos: {tracked}\nMensajes en 24 h: {m24}\nÚltima recogida: {last}\n"
                   "Resúmenes enviados: {sent}"),
        "never": "todavía no",
        "panel": "Panel: {url}\n(se abre en el ordenador donde funciona el programa)",
        "every": "cada {x}",
    },
    "it": {
        "sources": "{n} fonti", "messages": "{n} messaggi", "most": "I più discussi",
        "nothing": "Niente di importante {period}.",
        "p_min": "negli ultimi {n} min", "p_hour": "nell'ultima ora", "p_hours": "nelle ultime {n} h",
        "p_day": "nell'ultimo giorno", "p_days": "negli ultimi {n} giorni",
        "p_week": "nell'ultima settimana", "p_weeks": "nelle ultime {n} settimane",
        "help": ("Comandi di Sift:\n/list — i tuoi digest\n/now 1 — invia subito il digest n. 1\n"
                 "/pause 1 | /pause all — metti in pausa\n/resume 1 | /resume all — riattiva\n"
                 "/status — stato della raccolta\n/panel — indirizzo del pannello"),
        "no_digests": "Ancora nessun digest — creane uno nel pannello (/panel).",
        "next": "prossimo", "sources_short": "fonti", "not_found": "Digest non trovato. /list li mostra tutti.",
        "building": "Preparo “{name}”…", "not_sent": "Non inviato: {error}",
        "enabled": "Attivati: ", "paused": "In pausa: ", "nothing_word": "nessuno",
        "status": ("Chat seguite: {tracked}\nMessaggi in 24 h: {m24}\nUltima raccolta: {last}\n"
                   "Digest inviati: {sent}"),
        "never": "non ancora",
        "panel": "Pannello: {url}\n(si apre sul computer dove gira il programma)",
        "every": "ogni {x}",
    },
    "pt": {
        "sources": "{n} fontes", "messages": "{n} mensagens", "most": "Mais comentados",
        "nothing": "Nada importante {period}.",
        "p_min": "nos últimos {n} min", "p_hour": "na última hora", "p_hours": "nas últimas {n} h",
        "p_day": "no último dia", "p_days": "nos últimos {n} dias",
        "p_week": "na última semana", "p_weeks": "nas últimas {n} semanas",
        "help": ("Comandos do Sift:\n/list — seus resumos\n/now 1 — enviar o resumo nº 1 agora\n"
                 "/pause 1 | /pause all — pausar\n/resume 1 | /resume all — reativar\n"
                 "/status — estado da coleta\n/panel — endereço do painel"),
        "no_digests": "Ainda não há resumos — crie um no painel (/panel).",
        "next": "próximo", "sources_short": "fontes", "not_found": "Resumo não encontrado. /list mostra todos.",
        "building": "Montando “{name}”…", "not_sent": "Não enviado: {error}",
        "enabled": "Ativados: ", "paused": "Pausados: ", "nothing_word": "nenhum",
        "status": ("Chats acompanhados: {tracked}\nMensagens em 24 h: {m24}\nÚltima coleta: {last}\n"
                   "Resumos enviados: {sent}"),
        "never": "ainda não",
        "panel": "Painel: {url}\n(abre no computador onde o programa roda)",
        "every": "a cada {x}",
    },
    "nl": {
        "sources": "{n} bronnen", "messages": "{n} berichten", "most": "Meest besproken",
        "nothing": "Niets belangrijks {period}.",
        "p_min": "in de laatste {n} min", "p_hour": "in het laatste uur", "p_hours": "in de laatste {n} uur",
        "p_day": "in de laatste dag", "p_days": "in de laatste {n} dagen",
        "p_week": "in de laatste week", "p_weeks": "in de laatste {n} weken",
        "help": ("Sift-commando's:\n/list — je digests\n/now 1 — digest nr. 1 nu versturen\n"
                 "/pause 1 | /pause all — pauzeren\n/resume 1 | /resume all — hervatten\n"
                 "/status — status van het verzamelen\n/panel — adres van het paneel"),
        "no_digests": "Nog geen digests — maak er een in het paneel (/panel).",
        "next": "volgende", "sources_short": "bronnen", "not_found": "Digest niet gevonden. /list toont ze allemaal.",
        "building": "“{name}” wordt gemaakt…", "not_sent": "Niet verstuurd: {error}",
        "enabled": "Ingeschakeld: ", "paused": "Gepauzeerd: ", "nothing_word": "niets",
        "status": ("Gevolgde chats: {tracked}\nBerichten in 24 u: {m24}\nLaatste verzameling: {last}\n"
                   "Verstuurde digests: {sent}"),
        "never": "nog niet",
        "panel": "Paneel: {url}\n(opent op de computer waar het programma draait)",
        "every": "elke {x}",
    },
    "tr": {
        "sources": "{n} kaynak", "messages": "{n} mesaj", "most": "En çok konuşulanlar",
        "nothing": "{period} önemli bir şey yok.",
        "p_min": "son {n} dakikada", "p_hour": "son bir saatte", "p_hours": "son {n} saatte",
        "p_day": "son bir günde", "p_days": "son {n} günde",
        "p_week": "son bir haftada", "p_weeks": "son {n} haftada",
        "help": ("Sift komutları:\n/list — özetlerin\n/now 1 — 1 numaralı özeti şimdi gönder\n"
                 "/pause 1 | /pause all — duraklat\n/resume 1 | /resume all — devam ettir\n"
                 "/status — toplama durumu\n/panel — panel adresi"),
        "no_digests": "Henüz özet yok — panelde bir tane oluştur (/panel).",
        "next": "sonraki", "sources_short": "kaynak", "not_found": "Özet bulunamadı. /list hepsini gösterir.",
        "building": "“{name}” hazırlanıyor…", "not_sent": "Gönderilmedi: {error}",
        "enabled": "Açıldı: ", "paused": "Duraklatıldı: ", "nothing_word": "hiçbiri",
        "status": ("Takip edilen sohbet: {tracked}\n24 saatteki mesaj: {m24}\nSon toplama: {last}\n"
                   "Gönderilen özet: {sent}"),
        "never": "henüz yok",
        "panel": "Panel: {url}\n(programın çalıştığı bilgisayarda açılır)",
        "every": "{x} bir",
    },
    "cs": {
        "sources": "zdroje: {n}", "messages": "zprávy: {n}", "most": "Nejvíc probírané",
        "nothing": "{period} nic důležitého.",
        "p_min": "za posledních {n} min", "p_hour": "za poslední hodinu", "p_hours": "za posledních {n} h",
        "p_day": "za poslední den", "p_days": "za posledních {n} dní",
        "p_week": "za poslední týden", "p_weeks": "za posledních {n} týdnů",
        "help": ("Příkazy Siftu:\n/list — vaše přehledy\n/now 1 — poslat přehled č. 1 hned\n"
                 "/pause 1 | /pause all — pozastavit\n/resume 1 | /resume all — znovu zapnout\n"
                 "/status — stav sběru\n/panel — adresa panelu"),
        "no_digests": "Zatím žádné přehledy — vytvořte je v panelu (/panel).",
        "next": "další", "sources_short": "zdroje", "not_found": "Přehled nenalezen. /list ukáže všechny.",
        "building": "Připravuji „{name}“…", "not_sent": "Neodesláno: {error}",
        "enabled": "Zapnuto: ", "paused": "Pozastaveno: ", "nothing_word": "nic",
        "status": ("Sledované chaty: {tracked}\nZprávy za 24 h: {m24}\nPoslední sběr: {last}\n"
                   "Odeslané přehledy: {sent}"),
        "never": "zatím ne",
        "panel": "Panel: {url}\n(otevírá se na počítači, kde program běží)",
        "every": "každých {x}",
    },
    "id": {
        "sources": "{n} sumber", "messages": "{n} pesan", "most": "Paling banyak dibahas",
        "nothing": "Tidak ada yang penting {period}.",
        "p_min": "dalam {n} menit terakhir", "p_hour": "dalam satu jam terakhir", "p_hours": "dalam {n} jam terakhir",
        "p_day": "dalam sehari terakhir", "p_days": "dalam {n} hari terakhir",
        "p_week": "dalam seminggu terakhir", "p_weeks": "dalam {n} minggu terakhir",
        "help": ("Perintah Sift:\n/list — ringkasan Anda\n/now 1 — kirim ringkasan no. 1 sekarang\n"
                 "/pause 1 | /pause all — jeda\n/resume 1 | /resume all — lanjutkan\n"
                 "/status — status pengumpulan\n/panel — alamat panel"),
        "no_digests": "Belum ada ringkasan — buat di panel (/panel).",
        "next": "berikutnya", "sources_short": "sumber", "not_found": "Ringkasan tidak ditemukan. /list menampilkan semuanya.",
        "building": "Menyusun “{name}”…", "not_sent": "Tidak terkirim: {error}",
        "enabled": "Diaktifkan: ", "paused": "Dijeda: ", "nothing_word": "tidak ada",
        "status": ("Obrolan dipantau: {tracked}\nPesan dalam 24 jam: {m24}\nPengumpulan terakhir: {last}\n"
                   "Ringkasan terkirim: {sent}"),
        "never": "belum ada",
        "panel": "Panel: {url}\n(terbuka di komputer tempat program berjalan)",
        "every": "setiap {x}",
    },
    "ja": {
        "sources": "ソース {n} 件", "messages": "メッセージ {n} 件", "most": "話題の多いもの",
        "nothing": "{period}、重要なものはありませんでした。",
        "p_min": "直近 {n} 分", "p_hour": "直近 1 時間", "p_hours": "直近 {n} 時間",
        "p_day": "直近 1 日", "p_days": "直近 {n} 日",
        "p_week": "直近 1 週間", "p_weeks": "直近 {n} 週間",
        "help": ("Sift のコマンド：\n/list — ダイジェストの一覧\n/now 1 — ダイジェスト 1 番を今すぐ送信\n"
                 "/pause 1 | /pause all — 一時停止\n/resume 1 | /resume all — 再開\n"
                 "/status — 収集の状況\n/panel — パネルのアドレス"),
        "no_digests": "ダイジェストはまだありません — パネルで作成してください（/panel）。",
        "next": "次回", "sources_short": "ソース", "not_found": "ダイジェストが見つかりません。/list で一覧を表示します。",
        "building": "「{name}」を作成中…", "not_sent": "送信できませんでした：{error}",
        "enabled": "有効にしました：", "paused": "一時停止しました：", "nothing_word": "なし",
        "status": ("追跡中のチャット：{tracked}\n24 時間のメッセージ：{m24}\n最後の収集：{last}\n"
                   "送信済みダイジェスト：{sent}"),
        "never": "まだありません",
        "panel": "パネル：{url}\n（プログラムが動いているコンピューターで開きます）",
        "every": "{x}ごと",
    },
    "zh": {
        "sources": "{n} 个来源", "messages": "{n} 条消息", "most": "讨论最多",
        "nothing": "{period}没有重要内容。",
        "p_min": "最近 {n} 分钟", "p_hour": "最近 1 小时", "p_hours": "最近 {n} 小时",
        "p_day": "最近 1 天", "p_days": "最近 {n} 天",
        "p_week": "最近 1 周", "p_weeks": "最近 {n} 周",
        "help": ("Sift 命令：\n/list — 你的摘要\n/now 1 — 立即发送 1 号摘要\n"
                 "/pause 1 | /pause all — 暂停\n/resume 1 | /resume all — 恢复\n"
                 "/status — 收集状态\n/panel — 面板地址"),
        "no_digests": "还没有摘要 —— 请在面板中创建（/panel）。",
        "next": "下次", "sources_short": "个来源", "not_found": "未找到摘要。/list 可查看全部。",
        "building": "正在生成“{name}”…", "not_sent": "未发送：{error}",
        "enabled": "已启用：", "paused": "已暂停：", "nothing_word": "无",
        "status": ("关注的聊天：{tracked}\n24 小时内消息：{m24}\n上次收集：{last}\n"
                   "已发送摘要：{sent}"),
        "never": "尚无",
        "panel": "面板：{url}\n（在运行程序的电脑上打开）",
        "every": "每 {x}",
    },
    "ko": {
        "sources": "출처 {n}개", "messages": "메시지 {n}개", "most": "가장 많이 논의된 내용",
        "nothing": "{period} 동안 중요한 내용이 없었습니다.",
        "p_min": "최근 {n}분", "p_hour": "최근 1시간", "p_hours": "최근 {n}시간",
        "p_day": "최근 하루", "p_days": "최근 {n}일",
        "p_week": "최근 1주", "p_weeks": "최근 {n}주",
        "help": ("Sift 명령:\n/list — 내 다이제스트\n/now 1 — 1번 다이제스트를 지금 보내기\n"
                 "/pause 1 | /pause all — 일시 중지\n/resume 1 | /resume all — 다시 켜기\n"
                 "/status — 수집 상태\n/panel — 패널 주소"),
        "no_digests": "아직 다이제스트가 없습니다 — 패널에서 만드세요(/panel).",
        "next": "다음", "sources_short": "출처", "not_found": "다이제스트를 찾을 수 없습니다. /list로 전체를 볼 수 있습니다.",
        "building": "“{name}” 만드는 중…", "not_sent": "보내지 못함: {error}",
        "enabled": "켜짐: ", "paused": "일시 중지됨: ", "nothing_word": "없음",
        "status": ("추적 중인 채팅: {tracked}\n24시간 메시지: {m24}\n마지막 수집: {last}\n"
                   "보낸 다이제스트: {sent}"),
        "never": "아직 없음",
        "panel": "패널: {url}\n(프로그램이 실행 중인 컴퓨터에서 열립니다)",
        "every": "{x}마다",
    },
    "hi": {
        "sources": "{n} स्रोत", "messages": "{n} संदेश", "most": "सबसे ज़्यादा चर्चित",
        "nothing": "{period} कुछ ज़रूरी नहीं मिला।",
        "p_min": "पिछले {n} मिनट में", "p_hour": "पिछले एक घंटे में", "p_hours": "पिछले {n} घंटे में",
        "p_day": "पिछले एक दिन में", "p_days": "पिछले {n} दिनों में",
        "p_week": "पिछले एक सप्ताह में", "p_weeks": "पिछले {n} सप्ताह में",
        "help": ("Sift कमांड:\n/list — आपके डाइजेस्ट\n/now 1 — डाइजेस्ट नंबर 1 अभी भेजें\n"
                 "/pause 1 | /pause all — रोकें\n/resume 1 | /resume all — फिर चालू करें\n"
                 "/status — संग्रह की स्थिति\n/panel — पैनल का पता"),
        "no_digests": "अभी कोई डाइजेस्ट नहीं — पैनल में बनाएँ (/panel)।",
        "next": "अगला", "sources_short": "स्रोत", "not_found": "डाइजेस्ट नहीं मिला। /list सभी दिखाता है।",
        "building": "“{name}” बनाया जा रहा है…", "not_sent": "नहीं भेजा गया: {error}",
        "enabled": "चालू किए: ", "paused": "रोके गए: ", "nothing_word": "कुछ नहीं",
        "status": ("ट्रैक की गई चैट: {tracked}\n24 घंटे में संदेश: {m24}\nपिछला संग्रह: {last}\n"
                   "भेजे गए डाइजेस्ट: {sent}"),
        "never": "अभी नहीं",
        "panel": "पैनल: {url}\n(उसी कंप्यूटर पर खुलता है जहाँ प्रोग्राम चल रहा है)",
        "every": "हर {x}",
    },
}


def tr(lang: str, key: str, **kw) -> str:
    table = TEXTS.get(lang) or TEXTS["en"]
    text = table.get(key) or TEXTS["en"].get(key, key)
    text = text.format(**kw) if kw else text
    one = SINGULAR.get(lang)
    if one:  # "1 messages" → "1 message"
        text = re.sub(r"(^|[^\d.,])1 (" + "|".join(one) + r")\b", lambda m: m.group(1) + "1 " + one[m.group(2)], text)
    return text


SINGULAR = {
    "en": {"messages": "message", "sources": "source"},
    "de": {"Nachrichten": "Nachricht", "Quellen": "Quelle"},
    "fr": {"messages": "message", "sources": "source"},
    "es": {"mensajes": "mensaje", "fuentes": "fuente"},
    "it": {"messaggi": "messaggio", "fonti": "fonte"},
    "pt": {"mensagens": "mensagem", "fontes": "fonte"},
    "nl": {"berichten": "bericht", "bronnen": "bron"},
}


def period_phrase(seconds: int, lang: str) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return tr(lang, "p_min", n=minutes)
    hours = round(minutes / 60)
    if hours % 168 == 0:
        w = hours // 168
        return tr(lang, "p_week") if w == 1 else tr(lang, "p_weeks", n=w)
    if hours % 24 == 0:
        d = hours // 24
        return tr(lang, "p_day") if d == 1 else tr(lang, "p_days", n=d)
    return tr(lang, "p_hour") if hours == 1 else tr(lang, "p_hours", n=hours)
