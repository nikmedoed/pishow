# PiShow for LG webOS TV

[На русском](#на-русском) · [Pishow server setup](../README.MD)

The TV app plays photos and videos from a Pishow server on your local network. It has been tested on an LG TV with webOS 3.0. Start the server before connecting the TV.

## Install the ready-made IPK

1. Download the PiShow `.ipk` from [GitHub Releases](https://github.com/nikmedoed/pishow/releases). Install [webOS Dev Manager](https://github.com/webosbrew/dev-manager-desktop/releases/latest) on a computer on the same network as the TV.
2. On the TV, install **Developer Mode** from the LG store and sign in with an LG Developer account. Enable **Dev Mode Status**, restart the TV, reopen Developer Mode and enable **Key Server**. [LG Developer Mode guide](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app)
3. Add the TV in webOS Dev Manager using the IP address and passphrase shown in Developer Mode. In the TV's app list, choose **Install**, select the downloaded IPK and open **PiShow** on the TV.
4. Enter the server computer's local IP address. The default port is **7777** for the Docker package and **8000** when running `run.py` directly.

## Build and install from source on Windows

1. Install **Developer Mode** on the TV and sign in with your LG Developer account. Turn on **Dev Mode Status**, restart the TV, then reopen Developer Mode and turn on **Key Server**. Note the TV's IP address and passphrase. [LG Developer Mode guide](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app)
2. Install Node.js with npm. From the Pishow checkout in PowerShell, run the following commands with the TV's IP address in place of `TV_IP`. Enter the passphrase shown on the TV when prompted.

   ```powershell
   npm.cmd install --prefix "$env:LOCALAPPDATA/pishow-webos-cli" @webos-tools/cli@3.2.6
   & "$env:LOCALAPPDATA/pishow-webos-cli/node_modules/.bin/ares-setup-device.cmd" --add lg --info "host=TV_IP" --info "port=9922" --info "username=prisoner"
   & "$env:LOCALAPPDATA/pishow-webos-cli/node_modules/.bin/ares-novacom.cmd" --device lg --getkey
   .\update-webos.ps1
   ```

Run `.\update-webos.ps1` again to update the app. Use `-Device NAME` to select another configured TV, `-NoLaunch` to install without opening the app, or `-BuildOnly` to create an IPK without a TV connection. The package is written to `dist/webos/` with the version from `appinfo.json` in the filename.

## Connect and watch

Press **↑** to open the controls, select the server address button and enter your server address, for example `192.168.1.10:7777`. Use the port you started the server on. The TV remembers this address.

- When the controls are hidden, **→** advances to the next slide. **OK**, **↑**, **↓** and **←** reveal the controls.
- Use **←** and **→** to choose a control and **OK** to activate it. **Back** closes the panel.
- Open **Settings** to choose folders and playback options. You can also edit the TV's settings from `/admin` on another device.
- For background music, enable it in the TV settings and make sure the Pishow server can reach the MPD HTTP stream. The server decodes the stream with FFmpeg and sends the audio to the TV.

Extend the Developer Mode session before it expires. LG removes apps installed through Developer Mode when the mode is disabled.

## На русском

[Настройка сервера Pishow](../README.ru.md)

Это клиент PiShow для телевизоров LG. Сервер PiShow находится в сети пользователя и управляет очередью слайдов. Телевизор загружает фотографии и видео напрямую, а для фоновой музыки подключается к потоку MPD.

## Установка готового IPK

1. Скачайте файл PiShow с расширением `.ipk` со страницы [релизов GitHub](https://github.com/nikmedoed/pishow/releases). Установите [webOS Dev Manager](https://github.com/webosbrew/dev-manager-desktop/releases/latest) на компьютер в той же сети, что и телевизор.
2. На телевизоре установите из магазина LG приложение **Developer Mode** и войдите с аккаунтом LG Developer. Включите **Dev Mode Status**, перезагрузите телевизор, снова откройте Developer Mode и включите **Key Server**. [Инструкция LG](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app)
3. В webOS Dev Manager добавьте телевизор по IP-адресу и Passphrase с экрана Developer Mode. В списке приложений нажмите **Install**, выберите скачанный IPK и откройте **PiShow** на телевизоре.
4. Введите локальный IP компьютера с сервером. Порт по умолчанию — **7777** для Docker и **8000** при запуске через `run.py`.

## Сборка и установка из исходников через Developer Mode

Инструкция рассчитана на Windows и телевизор с webOS 3.0. Клиент проверен на одном таком телевизоре. Понадобятся Node.js с npm, компьютер и телевизор в одной сети и работающий сервер PiShow с маршрутами `/tv/slide` и `/tv/music`. Для музыки также нужен настроенный HTTP-поток MPD, доступный телевизору.

1. Установите на телевизор приложение **Developer Mode** из магазина LG. Войдите с аккаунтом [LG Developer](https://developer.lge.com/), включите **Dev Mode Status** и дождитесь перезагрузки.
2. Снова откройте Developer Mode и включите **Key Server**. Запишите IP-адрес телевизора и отображаемый на экране Passphrase. Подробности есть в [инструкции LG](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app).
3. Откройте PowerShell в корне репозитория PiShow и установите webOS CLI:

   ```powershell
   npm.cmd install --prefix "$env:LOCALAPPDATA/pishow-webos-cli" @webos-tools/cli@3.2.6
   ```

4. Добавьте телевизор в настройки CLI. Вместо `TV_IP` укажите адрес телевизора с экрана Developer Mode:

   ```powershell
   & "$env:LOCALAPPDATA/pishow-webos-cli/node_modules/.bin/ares-setup-device.cmd" --add lg --info "host=TV_IP" --info "port=9922" --info "username=prisoner"
   ```

5. Получите ключ. При запросе введите Passphrase с экрана телевизора, соблюдая регистр:

   ```powershell
   & "$env:LOCALAPPDATA/pishow-webos-cli/node_modules/.bin/ares-novacom.cmd" --device lg --getkey
   ```

6. Соберите, установите и запустите приложение:

   ```powershell
   .\update-webos.ps1
   ```

Команда использует устройство с именем `lg`. Для другого имени передайте `-Device имя`. Параметр `-NoLaunch` устанавливает приложение без запуска, а `-BuildOnly` только собирает пакет. Сборка сохраняется в `dist/webos/`, версия из `appinfo.json` входит в имя файла. Для обновления снова запустите скрипт из корня проекта. Ключи и настройки устройства CLI хранит вне репозитория.

## Использование

Нажмите **↑**, выберите кнопку адреса сервера, введите адрес PiShow, например `192.168.1.10:7777`, и нажмите **Подключить**. Укажите порт, на котором запущен сервер. Телевизор запомнит адрес.

- Когда панель скрыта, **→** переключает слайд, а **OK**, **↑**, **↓** и **←** открывают панель.
- На панели стрелки **←** и **→** выбирают кнопку, **OK** выполняет действие, **Back** закрывает панель.
- Выберите **Настройки**, чтобы изменить папки, показ и звук. Эти параметры также доступны через `/admin`.

Настройте показ в `/admin` сервера PiShow, выбрав устройство **PiShow LG TV**. У него отдельная очередь, при первом подключении включены плавный показ и фоновая музыка. Для клипов включите только **Video sound**, для тишины выключите оба источника, для постоянной музыки включите только **Music (MPD stream)**. Если включены оба, звук ролика накладывается на музыку. Сервер декодирует MPD через FFmpeg и передаёт стерео PCM по WebSocket (/tv/pcm, около 1,4 Мбит/с). Телевизор воспроизводит его через Web Audio независимо от видеоплеера.

Если приложение сообщает об отсутствии связи, проверьте адрес и доступность Pishow с телевизора. Если музыка не играет, проверьте настройку фоновой музыки, работу MPD и доступность его HTTP-потока с сервера Pishow. Адрес потока задаётся через `MPD_STREAM_URL`. [Настройка MPD](../README.ru.md#фото-видео-и-музыка)

## Срок Developer Mode

Приложение остаётся установленным, пока Developer Mode включён и срок сессии не истёк. После отключения режима LG удаляет приложения, установленные через него. Оставшееся время видно в Developer Mode; продлите его кнопкой **Extend Session Time** до истечения срока. Если режим отключился, включите его снова и повторите установку, при необходимости заново получив ключ.

## Заметки о публикации в LG Apps

Цель — опубликовать приложение в магазине LG, чтобы пользователи могли устанавливать его на совместимые телевизоры. Публикация пока не выполнялась.

### До подачи

- Подтвердить в LG Seller Lounge, доступны ли новые публикации для **webOS 3.0**, нужной модели и страны. Целевые версии выбираются при подаче, но доступность webOS 3.0 пока не проверена. [Ответ LG о выборе версий](https://forum.webostv.developer.lge.com/t/app-runs-on-a-specified-webos-version/3222)
- Проверить первый запуск на телевизоре с чистыми настройками. Клиент сразу открывает форму подключения, где пользователь вводит адрес своего PiShow.
- Проверить на телевизоре управление пультом, длительный показ, музыку, видео, восстановление после пропадания сети и поведение при недоступном сервере или MPD.
- Уточнить у LG, как проверяющие смогут испытать приложение с отдельным сервером в локальной сети. Подготовить доступный им тестовый сценарий и данные в соответствии с ответом LG.
- Проверить текущие требования к карточке, размерам изображений, документам и конфиденциальности. Подготовить описание, скриншоты, иконки и сценарий использования.
- Выполнить актуальный [контрольный список LG](https://webostv.developer.lge.com/distribute/app-self-checklist) и сохранить результаты проверок.

### Подача

1. Зарегистрироваться в [LG Seller Lounge](https://seller.lgappstv.com/). LG предусматривает учётные записи физического лица и компании.
2. Создать карточку приложения, выбрать страны и поддерживаемые версии webOS, загрузить IPK и запрошенные материалы.
3. Отправить приложение на проверку LG. При замечаниях исправить их и повторно подать сборку.
4. После одобрения выпустить приложение в выбранных регионах и проверить установку из магазина на целевом телевизоре.

LG описывает этапы проверки и регистрацию в [App Ecosystem](https://webostv.developer.lge.com/distribute/app-ecosystem). Текущие сроки, возможные сборы и условия доступности следует уточнить при регистрации.

### После выпуска

Изменения клиента подаются как обновление приложения и проходят проверку LG. Сервер PiShow развивается отдельно; при изменении его API нужно сохранять совместимость с опубликованным клиентом или учитывать порядок выпуска версий.
