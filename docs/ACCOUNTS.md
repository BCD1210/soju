# Accounts and Discover

Soju 1.6 adds owned-library imports and store discovery to the native app.

| Feature | Steam | GOG | Epic Games | Battle.net |
| --- | --- | --- | --- | --- |
| Installed games in Soju environments | Yes | Yes | Yes | Yes |
| Owned, uninstalled games | Official Steam sign-in | Galaxy local library import | Not yet | Not yet |
| Search results inside Soju | Yes | Yes | Official store link | Official store link |
| Purchases and downloads | Official client/store | Official client/store | Official client/store | Official client/store |

## Import your Steam library

Use **Open Steam** in **Stores** to open the Windows client. Soju finds
installed games without a web sign-in. The optional import adds games you own but haven't installed.

1. Choose **… → Import owned games…** on the Steam row in **Stores**.
2. Complete sign-in on the official Steam page, including QR sign-in or Steam Guard if requested.
3. Soju imports the signed-in account's game list when it becomes available.
4. Later, **Sync owned games** opens the same flow and reuses the web session while Steam allows it.
   If the page cannot finish loading, choose **Retry import**. Cancel keeps the previous import.

No personal API key or profile URL is required. The sign-in window shows the current official Steam host.
Your password and Steam Guard entries go to Steam's own page; Soju does not provide a password form or read its fields.
WebKit keeps the web session in Soju's local website data, separate from your browser and Steam client.
**Disconnect library** removes this local session and the imported list. Before an import succeeds,
**Clear saved library sign-in** clears just the web session. Other browsers and the Steam client stay signed in.

The importer reads the signed-in user's All Games page or calls Valve's
[GetOwnedGames service](https://partner.steamgames.com/doc/webapi/iplayerservice#GetOwnedGames)
within Steam's web page using that page's existing session. Only the Steam account ID, game IDs and names
are passed to the local library helper; the saved account label is masked. Session cookies and web tokens are never sent to the helper,
written into the library snapshot or logged by Soju.

This is an embedded official website sign-in, not a Valve-approved OAuth integration.
Steam's website data format can change. An unavailable, private, incomplete or failed response leaves the
last imported library unchanged. Free games the account has played are included when Steam returns them.
Purchases, installations and the Windows Steam client's login still belong to the official client/store.

## Import GOG GALAXY

1. Open **GOG GALAXY**, sign in, and let the owned game library finish loading.
2. Return to **Accounts** in Soju and choose **Refresh account list**.
3. If Galaxy has cached multiple accounts, choose the account to import.
4. Choose **Import from Galaxy**.

The importer reads Galaxy's local database in read-only mode. It checks the selected account's ownership records,
excludes DLC records, and obtains game titles from local product/title metadata.
It does not read passwords, authentication tokens, activation keys or product authorization secrets.
Galaxy itself contacts GOG to refresh its account library; Soju imports the snapshot already saved on this Mac.
If the database is busy, incomplete or has an unsupported schema, the previous import remains intact.

## Connect Xbox PC (Microsoft Store)

1. In **Platforms**, install **Xbox PC**. This builds the Xodus backend on your Mac (a few minutes the first time).
2. In **Accounts**, choose a store region and **Sign in to Microsoft**. Microsoft's own sign-in page opens in a separate window.
3. After sign-in, Soju imports the games you own and your PC Game Pass games. Use **Sync Xbox library** later to refresh.

Soju saves product IDs, titles, package format, box art and the Xbox gamertag (shown as the account label). It does not save the account e-mail. The sign-in itself
stays in the macOS Keychain ("Xodus Service"); **Sign Out…** signs out and removes the import, even when the Xbox PC backend was removed.
Owned Xbox games show **Download**. Downloads run beside other work, can be stopped and resume later.
To download to an external drive, use **Change…** next to the download location under Xbox PC and pick a folder on an APFS, Mac OS Extended or exFAT drive. Games on a drive that is not plugged in stay in the library as **Drive not connected**.
Games packaged as MSIXVC2 cannot be downloaded yet. **Play** starts a downloaded game on Soju's engine (experimental; needs the CX engine and Apple GPTK). Quitting the game copies its saves back into the game folder.

## Use your library

**All games**, **Installed** and **Not installed** filters distinguish local installations from imported ownership.
When a game is both installed and imported, the current installation record wins, so it appears once.
An imported entry alone is never treated as proof that a game is installed or runnable.

Steam's **Install** button opens the official Steam installation flow. Xbox PC's **Download** button downloads in Soju.
GOG's **Galaxy** button opens Galaxy; choose the game there to install it.
Set up the corresponding platform first if it is not installed. Return to Soju and refresh after installation.
The ordinary Play action always rechecks the local installation record.

Account snapshots are saved under `~/.battlenet-macos/account-libraries` with private file permissions.
Favorites and recently opened game requests remain local. **Disconnect** removes the selected import and, for Steam,
its saved Soju web session. Installed games are preserved. Imports are manual snapshots; they do not update automatically in the background.

## Discover

Enter a game name and choose the store region: US/USD, Korea/KRW, UK/GBP, Germany/EUR or Japan/JPY.
Soju searches the public Steam and GOG catalog endpoints in parallel.
Results include titles, store artwork, prices where returned, and an installed/owned badge for matching platform IDs.
A failed store does not hide results from the other store. Missing prices are labeled **View price in store**.

**View in store** opens the official product page in your default browser. Search links are also available for
Steam, GOG, Epic Games and Battle.net. No purchases are submitted by Soju.

Listings may include DLC and bundles. Prices are region-dependent and can change at checkout.
Store availability or a listed macOS version is not a compatibility guarantee for the Windows version running through Soju.
Search queries go to Steam/GOG and result artwork loads from their CDNs. Your library is not uploaded to either store
to produce ownership badges, and no telemetry or analytics are added.

## CLI and maintenance

```bash
soju library
soju game <installed-id>
soju game-install <owned-id>
soju search "The Witcher 3" --country US
```

The Steam library reader executes inside the official Steam page and returns a metadata-only snapshot.
The local service bridge accepts that snapshot through stdin and validates it before replacing the saved import.
No Steam password, cookie, token or API key is accepted by the helper.
`library_services.py` owns provider parsing, bounded responses, read-only Galaxy queries and atomic local imports.

Steam's website, store catalogs and Galaxy's local schema can change independently of Soju.
Provider failures are shown as recoverable errors rather than empty successful account imports.
Tests cover account separation, ownership/DLC filtering, private Steam responses, cache preservation, secret-free errors,
private cache permissions, safe product/artwork URLs, partial search failures and installed/owned merging.
