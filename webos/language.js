var tvText = (function () {
    "use strict";
    var russian = /^ru(?:-|$)/i.test(navigator.language || "ru");
    var english = {
        "Подключение к PiShow…": "Connecting to PiShow…",
        "Ⅱ   Пауза": "Ⅱ   Paused",
        "Загружаю следующий кадр…": "Loading the next slide…",
        "Выбор": "Select",
        "Подтвердить": "Confirm",
        "Скрыть": "Hide",
        "Пауза": "Pause",
        "Следующий": "Next",
        "Музыка · пауза": "Pause music",
        "Настройки": "Settings",
        "Настройки показа": "Slideshow settings",
        "Воспроизведение": "Playback",
        "Папки — отметьте или запустите": "Folders — select or play",
        "Сохранить": "Save",
        "Сохранить и вернуться": "Save and return",
        "Отмена": "Cancel",
        "Начать очередь заново": "Restart queue",
        "Адрес сервера": "Server address",
        "Адрес сервера PiShow": "PiShow server address",
        "Первое число IP": "First IP octet",
        "Второе число IP": "Second IP octet",
        "Третье число IP": "Third IP octet",
        "Четвёртое число IP": "Fourth IP octet",
        "Порт": "Port",
        "Домен": "Domain",
        "Переключить тип адреса": "Switch address type",
        "Введите доменное имя сервера": "Enter the server hostname",
        "Подключить": "Connect",
        "Фоновая музыка MPD": "MPD background music",
        "Только фотографии": "Photos only",
        "Порядок": "Order",
        "Имена файлов": "File names",
        "Счётчик кадров": "Slide counter",
        "Звук видео": "Video sound",
        "Фон видео": "Video background",
        "Продолжить": "Resume",
        "Музыка · играть": "Play music",
        "По порядку": "Sequential",
        "Случайный": "Random",
        "Живой": "Live",
        "Статичный": "Static",
        "Вкл": "On",
        "Выкл": "Off",
        "Выбрано ": "Selected ",
        "По умолчанию": "Default",
        "Корневая папка": "Root folder",
        "Запустить": "Play",
        "Вернуть папки по умолчанию": "Restore default folders",
        "Время показа фото, сек.": "Photo duration (s)",
        "Видео": "Video",
        "Только имя": "Name only",
        "Полный путь": "Full path",
        "Имя устройства": "Device name",
        "Загрузка…": "Loading…",
        "Настройки недоступны. Проверьте подключение и версию сервера.": "Settings unavailable. Check the connection and server version.",
        "Укажите время показа от 5 секунд.": "Set a duration of at least 5 seconds.",
        "Выберите папку или верните папки по умолчанию.": "Select a folder or restore the defaults.",
        "Сохранение…": "Saving…",
        "Не удалось сохранить. Попробуйте ещё раз.": "Could not save. Try again.",
        "Сохранено": "Saved",
        "MPD: сервер не запустил музыку": "MPD: server could not start music",
        "MPD: не удалось открыть аудиопоток": "MPD: could not open audio stream",
        "MPD: соединение закрыто (": "MPD: connection closed (",
        "MPD: нет аудиоданных": "MPD: no audio data",
        ". Повтор через 5 с": ". Retrying in 5 s",
        "Не удалось приостановить MPD": "Could not pause MPD",
        "Нет связи с PiShow. Проверьте адрес в настройках.": "Cannot reach PiShow. Check the server address in settings.",
        "Нет доступных файлов": "No files available",
        "Не удалось открыть фото": "Could not open photo",
        "Видео остановилось. Перехожу к следующему": "Video stalled. Skipping to the next slide",
        "Для видео без звука обновите сервер PiShow": "Update the PiShow server to play muted video",
        "Не удалось открыть видео": "Could not open video",
        "Введите четыре числа от 0 до 255": "Enter four numbers from 0 to 255",
        "Введите порт от 1 до 65535": "Enter a port from 1 to 65535",
        "Проверяю подключение…": "Checking connection…",
        "PiShow по этому адресу не отвечает. Проверьте адрес и порт.": "PiShow did not respond. Check the address and port.",
        "Ищу сервер PiShow…": "Looking for the PiShow server…",
        "PiShow не найден. Укажите адрес сервера.": "PiShow not found. Enter the server address."
    };
    document.documentElement.lang = russian ? "ru" : "en";
    function translate(text) {
        return russian ? text : english[text] || text;
    }
    var elements = document.querySelectorAll("button, h2, header, label, small, p, [aria-label], #status, #paused, #loading");
    for (var i = 0; i < elements.length; i++) {
        var element = elements[i];
        if (element.hasAttribute("aria-label")) {
            element.setAttribute("aria-label", translate(element.getAttribute("aria-label")));
        } else {
            element.textContent = translate(element.textContent.trim());
        }
    }
    return translate;
}());
