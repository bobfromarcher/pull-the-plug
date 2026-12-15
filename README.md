# Pull the Plug

**The new site is up. Is its Order button still using the old host?**

A repeatable website move rehearsal with two fictional businesses: a restaurant with an order link, and a bike shop with a quote form and a legacy redirect. The illustrated browser demo shows the restaurant.

## Try it two ways

| Start here | What happens |
| --- | --- |
| **[Play the browser demo](https://bobfromarcher.github.io/pull-the-plug/)** (or open `index.html` locally) | Follow the copy before shutdown, while its ordering link is down, and after the fix. Copy a redacted demo receipt. This illustration does not shut down a real host or run any checks. |
| **Run `python3 proof.py`** | Start fictional servers on your computer, stop the old one, and check whether the menu remains available and where the order link goes. |

Download the ZIP or clone the repository. To run the proof, use Python 3.8 or newer from the repository root. No packages to install. On Windows, use `py -3 proof.py` if `python3` isn't available.

### Example receipt

The script prints JSON. This table summarizes the expected receipt:

| Stage | Menu | Order link |
| --- | --- | --- |
| `before` | Seen | Correct order page reached |
| `old_fixture_shut_down` | Seen | Connection refused |
| `retargeted` | Seen | Correct order page reached |

The menu check compares the same items and prices across all three stages. The proof also checks that it rejects plausible failures, including a wrong order page with an HTTP 200 response, an unexpected redirect, or an altered price. It exits nonzero if an expectation fails. Payment and email are marked `not tested`.

## Run both rehearsals

```sh
python3 proof.py --fixture all --format markdown
python3 -B -m unittest -v
```

**The Lunch Counter** follows the order page. **Sprocket & Spoke Bike Repair** checks whether the quote form declares its required fields and a POST, reaches the exact action page by GET without submitting, and compares a legacy 301 to its expected target. It checks that target separately and does not follow the redirect. The Markdown and JSON receipts omit network addresses and form inputs.

## What this proves

The local run checks what happens to the same menu or brochure and its customer action after the old fixture server stops. The bike shop also checks a form declaration and a legacy redirect. These are local HTTP checks, not proof of browser rendering, browser history restoration, real form or order delivery, payment, email, DNS, TLS, or a live migration. A passing receipt is not clearance to cancel a provider.

## Testing and contributions

Run `python3 proof.py --fixture all` and check that both receipts show all three stages and reject the deliberately wrong controls. Open `index.html` separately and make sure the three illustrated states are understandable with a keyboard and on a narrow screen. Report what happened, what you expected, and your Python or browser version.

Use only fictional fixtures and loopback addresses in executable tests. Don't add live destinations, customer details, credentials, or analytics. The script stops only the old fixture server it starts itself.

**Release files:** `index.html` is the static site entry point. `proof.py` is the local test entry point; static hosting doesn't execute it.
