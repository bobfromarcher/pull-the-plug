# Pull the Plug

**The new site is up. Is its Order button still using the old host?**

A small, repeatable website move rehearsal built around a fictional restaurant. The menu survives the move in both versions. The order link only survives in one.

## Try it two ways

| Start here | What happens |
| --- | --- |
| **[Play the browser demo](https://bobfromarcher.github.io/pull-the-plug/)** (or open `index.html` locally) | Follow the original site, the broken copy, and the fixed copy. This is a static illustration; it doesn't shut anything down or run checks. |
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

## What this proves

The local run shows that a website can load after a move while its order link still depends on the old host. It checks a fictional menu and order destination only. It doesn't submit an order, take payment, verify receipt in an inbox, change DNS, transfer a domain, or migrate a real website. A passing receipt is not clearance to cancel a provider.

## Testing and contributions

Run `python3 proof.py` and check that the receipt shows all three stages and passing negative controls. Open `index.html` separately and make sure the three illustrated states are understandable with a keyboard and on a narrow screen. Report what happened, what you expected, and your Python or browser version.

Use only fictional fixtures and loopback addresses in executable tests. Don't add live destinations, customer details, credentials, or analytics. The script stops only the old fixture server it starts itself.

**Release files:** `index.html` is the static site entry point. `proof.py` is the local test entry point; static hosting doesn't execute it.
