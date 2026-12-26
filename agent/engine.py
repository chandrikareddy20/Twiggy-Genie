import asyncio
from datetime import datetime, timezone
import re
import time
from language import language, translate, render, meal
from planner import Plan, gemini, supplement

LABELS = {
    "search_restaurants": "Searching restaurants",
    "get_menu": "Checking menu, diet and allergens",
    "get_order_history": "Checking your orders and favourites",
    "view_cart": "Checking cart",
    "add_to_cart": "Adding dish",
    "update_cart": "Updating quantity",
    "remove_from_cart": "Removing dish",
    "replace_cart_item": "Replacing dish",
    "preview_order": "Preparing order preview",
    "place_order": "Submitting approval",
    "track_order": "Checking order status",
    "cancel_order": "Cancelling order",
}
READS = {
    "view_cart",
    "get_order_history",
    "track_order",
    "get_menu",
    "search_restaurants",
}
DIETS = {
    "Vegetarian": "veg",
    "Non-vegetarian": "nonveg",
    "Jain": "jain",
    "Eggetarian": "eggetarian",
}
RANK = ["nonveg", "eggetarian", "veg", "jain"]
KNOWN = {"peanut", "egg", "tree_nut", "dairy", "shellfish", "gluten", "soy"}
ALIASES = {
    "peanuts": "peanut",
    "milk": "dairy",
    "tree_nuts": "tree_nut",
    "soya": "soy",
    "eggs": "egg",
}
YES = r"(?:yes(?:,? (?:place my order|confirm|please))?|place my order|confirm(?: order)?)"
SECOND = r"(?:confirm again|yes,? confirm again|i confirm again)"
QUESTIONS = {
    "item": "Which dish do you mean?",
    "food": "What would you like to eat?",
    "order": "Which order do you mean?",
    "quantity": "How many would you like (1–99)?",
    "allergy": "Which specific allergen should I exclude?",
}


def norm(a):
    x = re.sub(r"[ -]", "_", a.lower().strip())
    return ALIASES.get(x, x)


def expired(p):
    return datetime.fromisoformat(
        p["expiresAt"].replace("Z", "+00:00")
    ) <= datetime.now(timezone.utc)


class Stop(Exception):
    pass


class Genie:
    def __init__(self, state, profile, mcp, emit, planner=gemini):
        self.s = state
        self.p = profile
        self.mcp = mcp
        self.emit = emit
        self.plan = planner
        self.stats = {"tools": 0, "tokens": 0}
        self.saved = state.setdefault("saved", {})
        self.rules = state.setdefault("rules", {})
        self.answer = ""
        self.trace = []
        self.pending = None

    def say(self, text):
        if not (
            self.pending
            and self.pending.get("preview", {}).get("text", "") + "\n" == text
        ):
            text = render(text, self.s.get("lang", "en"))
        self.answer += text
        self.emit("delta", text=text)

    def error(self, code, text):
        self.emit("error", code=code, message=text)
        self.say(text)
        raise Stop()

    async def tool(self, name, **args):
        if name not in LABELS or self.stats["tools"] >= 16:
            self.error(
                "LIMIT", "I reached the search limit. Can you narrow the cuisine?"
            )
        label = LABELS[name]
        for attempt in range(2):
            self.stats["tools"] += 1
            start = time.monotonic()
            self.emit("tool_start", name=name, label=label)
            try:
                async with asyncio.timeout(14):
                    result = await self.mcp(
                        name, {k: v for k, v in args.items() if v is not None}
                    )
                if not isinstance(result, dict) or not isinstance(
                    result.get("ok"), bool
                ):
                    raise ValueError()
            except Exception:
                result = {"ok": False, "error": {"code": "SERVICE_UNAVAILABLE"}}
            code = (
                "OK"
                if result["ok"]
                else (result.get("error") or {}).get("code", "FAILED")
            )
            self.trace.append(label + " · " + ("Done" if result["ok"] else code))
            self.emit(
                "tool_complete",
                name=name,
                label=label,
                code=code,
                latencyMs=round(1000 * (time.monotonic() - start)),
            )
            if result["ok"]:
                return result["data"]
            if code == "HIGH_VALUE_CONFIRMATION_REQUIRED" and name == "place_order":
                return None
            if (
                code == "SERVICE_UNAVAILABLE"
                and name in READS
                and not attempt
                and self.stats["tools"] < 16
            ):
                await asyncio.sleep(0.15)
                continue
            msg = {
                "BUDGET_EXCEEDED": "That exceeds the spending limit. Would you like a cheaper dish?",
                "ALLERGEN_CONFLICT": "That dish conflicts with your allergen restrictions. Would you like another dish?",
                "DIET_CONFLICT": "That dish conflicts with your diet. Would you like a different dish?",
                "RESTAURANT_CLOSED": "The restaurant is closed. Should I check other restaurants?",
                "CART_REPLACEMENT_REQUIRED": "Your cart is from another restaurant. Please review it before switching.",
                "ORDER_NOT_FOUND": "I couldn’t find that order in your account.",
                "CANCELLATION_NOT_ALLOWED": "This order can no longer be cancelled.",
                "UNAUTHORIZED": "Please sign in again.",
                "CART_CHANGED": "The cart changed. Please request a new preview.",
            }.get(code)
            if name == "place_order":
                msg = "I couldn’t verify placement. Check your orders before requesting another preview."
            self.error(
                code,
                msg
                or "I couldn’t verify that action. Check the current cart or order before trying again.",
            )

    def constraints(self, plan):
        r = self.rules
        ds = [
            DIETS.get(self.p["diet"], self.p["diet"]),
            self.saved.get("diet", "nonveg"),
            r.get("diet", "nonveg"),
            plan.diet or "nonveg",
        ]
        r["diet"] = max(ds, key=RANK.index)
        r["allergies"] = sorted(
            {
                norm(a)
                for a in self.p["allergies"]
                + self.saved.get("allergies", [])
                + r.get("allergies", [])
                + plan.allergies
            }
        )
        for key in ("budget", "minutes"):
            values = [
                x
                for x in (r.get(key), self.saved.get(key), getattr(plan, key))
                if x is not None
            ]
            if values:
                r[key] = min(values)
        self.cap = min(self.p["budget"], r.get("budget", self.p["budget"]))
        if plan.spice and plan.spice != "less":
            r["spice"] = plan.spice
        if plan.cuisine:
            r["cuisine"] = plan.cuisine
        if plan.restaurant:
            r["restaurant"] = plan.restaurant
        if plan.craving:
            r["craving"] = plan.craving

    def allowed(self, d):
        r = self.rules
        if (
            not d.get("available")
            or not d["restaurant"].get("open")
            or d.get("warnings")
        ):
            return False
        if not isinstance(d.get("allergens"), list):
            return False
        allergens = set(map(norm, d["allergens"]))
        if d.get("vegType") == "egg":
            allergens.add("egg")
        if r["diet"] in ("veg", "jain") and "egg" in allergens:
            return False
        if r["diet"] != "nonveg" and "shellfish" in allergens:
            return False
        if (
            allergens - KNOWN
            or set(r["allergies"]) - KNOWN
            or allergens.intersection(r["allergies"])
        ):
            return False
        if (
            d.get("vegType")
            not in {
                "veg": ["veg"],
                "jain": ["veg"],
                "eggetarian": ["veg", "egg"],
                "nonveg": ["nonveg", "veg", "egg"],
            }[r["diet"]]
        ):
            return False
        if r["diet"] == "jain" and d.get("jain") is not True:
            return False
        eta = d["restaurant"].get("eta")
        return not r.get("minutes") or (eta is not None and eta <= r["minutes"])

    def verify(self, cart):
        if (
            cart.get("errors")
            or cart["total"] > self.cap
            or any(not self.allowed(i["dish"]) for i in cart["items"])
        ):
            self.error(
                "CONSTRAINT_CONFLICT",
                "This cart conflicts with your diet, allergens, availability, delivery deadline or budget. Please remove the conflicting items before checkout.",
            )

    async def cart(self):
        c = await self.tool("view_cart")
        self.emit("cart", cart=c)
        self.s["version"] = c["version"]
        return c

    def ask(self, preview, second=False):
        self.pending = {"kind": "order", "preview": preview, "second": second}
        info = {k: preview[k] for k in ("version", "text", "total", "expiresAt", "eta")}
        self.emit("preview", preview=info)
        self.say(preview["text"] + "\n")
        msg = (
            f"Your total is ₹{preview['total']:.2f}. This exceeds ₹2,000. Reply “confirm again” to place this order."
            if second
            else "Place this order? Reply “yes, place my order” to approve."
        )
        self.say(msg)
        self.emit(
            "confirmation_required",
            kind="extra" if second else "order",
            total=preview["total"],
        )

    async def review(self, c):
        if not c["items"]:
            return self.say("Your cart is empty. What would you like to order?")
        self.verify(c)
        p = await self.tool("preview_order", version=c["version"], max_total=self.cap)
        self.verify(p)
        if (
            expired(p)
            or p["version"] != c["version"]
            or c["total"] != p["total"]
            or p["items"] != c["items"]
        ):
            self.error("STALE", "The quote changed. Please request another preview.")
        self.ask(p)

    async def approve(self, pending, answer):
        if not pending or pending["kind"] != "order":
            return self.say(
                "There is no active preview. Ask me to preview your cart first."
            )
        p = pending["preview"]
        if pending["second"] != bool(re.fullmatch(SECOND, answer)) or expired(p):
            return self.say(
                "This approval is no longer valid. Please request a fresh preview."
            )
        self.constraints(Plan(action="preview"))
        c = await self.cart()
        if (
            c["version"] != p["version"]
            or c["items"] != p["items"]
            or c["total"] != p["total"]
        ):
            return self.say("The cart changed. Please request a new preview.")
        self.verify(c)
        order = await self.tool(
            "place_order",
            confirmation_id=p["confirmationId"],
            version=p["version"],
            approved=True,
            extra_confirmed=pending["second"],
        )
        if order is None:
            if p["total"] <= 2000 or pending["second"]:
                self.error("STALE", "Request a fresh preview.")
            return self.ask(p, True)
        self.status(order)
        self.s["lastOrder"] = order["id"]
        self.s.pop("selection", None)
        await self.cart()

    def status(self, o):
        self.emit("order_status", orderId=o["id"], status=o["status"], eta=o["eta"])
        estimate = f" · ETA {o['eta']} minutes" if o["eta"] is not None else ""
        self.say(
            f"Order #{o['id']} · {o['restaurant']} · ₹{o['total']:.2f} · {o['status'].replace('_', ' ')}{estimate}"
        )

    async def orders(self, kind, text):
        history = (await self.tool("get_order_history"))["orders"]
        requested = re.search(r"\b[0-9a-f]{24}\b", text)
        if requested:
            history = [o for o in history if o["id"] == requested[0]]
        elif kind == "cancel":
            history = [o for o in history if o["cancellable"]]
        elif kind == "track":
            history = [
                o for o in history if o["status"] not in ("DELIVERED", "CANCELLED")
            ] or history
        if not history:
            return self.say("There’s no matching order on your account.")
        if kind == "cancel" and len(history) > 1:
            return self.say("Which order ID should I cancel?")
        o = await self.tool("track_order", order_id=history[0]["id"])
        self.status(o)
        if kind == "previous":
            self.say(
                "\n"
                + ", ".join(
                    f"{l['quantity']} × {l['dish']['name']}" for l in o["items"]
                )
            )
        if kind == "cancel":
            if not o["cancellable"]:
                return self.say("\nCancellation is no longer available.")
            self.pending = {"kind": "cancel", "id": o["id"]}
            self.emit("confirmation_required", kind="cancel")
            self.say("\nCancel this order? Reply “confirm cancellation”.")

    async def select(self, p, c, old=None):
        r = self.rules
        if r.get("minutes") and self.p.get("latitude") is None:
            self.say(
                "I need delivery coordinates to check your deadline. Can you add them in your profile?"
            )
            return
        if set(r["allergies"]) - KNOWN:
            self.say(
                "I can’t verify these allergens against the declared ingredients. Which specific ingredient do you need checked?"
            )
            return
        count = p.quantity or (old["quantity"] if old else 1)
        remaining = (
            self.cap
            - c["total"]
            + (old["dish"]["price"] * old["quantity"] if old else 0)
        )
        max_price = int(remaining // count)
        if max_price <= 0:
            return self.say(
                "There isn’t enough budget left. Would you like to reduce the quantity?"
            )
        filters = dict(
            max_price=max_price,
            diet=r["diet"],
            allergens=r["allergies"],
            max_eta=r.get("minutes"),
            spice_level=r.get("spice"),
            available=True,
        )
        chosen = self.s.get("requestedId")
        query = "" if chosen else r.get("craving", "")
        restaurants = (
            await self.tool(
                "search_restaurants",
                query=query or None,
                cuisine=r.get("cuisine"),
                city=self.p["city"],
                **filters,
            )
        )["restaurants"]
        history = await self.tool("get_order_history")
        fav = {d["id"] for d in history["favourites"]}
        fav.update(
            i["dish"]["id"]
            for o in history["orders"][:5]
            if o["status"] == "DELIVERED"
            for i in o["items"]
        )
        selected = self.s.get("selection", {})
        fixed = c["items"][0]["dish"]["restaurant"]["id"] if c["items"] else None
        restaurants = [
            x
            for x in restaurants
            if (not fixed or x["id"] == fixed)
            and (
                not r.get("restaurant")
                or r["restaurant"].lower() in x["name"].lower()
                or r["restaurant"].lower() == x["id"].lower()
            )
        ]
        if chosen:
            known = self.s.get("options", {})
            known.update(
                {l["dish"]["id"]: l["dish"]["restaurant"]["id"] for l in c["items"]}
            )
            if chosen not in known:
                return self.say(
                    "Please select a dish from the latest recommendations or your cart."
                )
            restaurants = [x for x in restaurants if x["id"] == known[chosen]]
        usual = {d["restaurant"]["id"] for d in history["favourites"]}
        usual.update(
            i["dish"]["restaurant"]["id"]
            for o in history["orders"][:5]
            if o["status"] == "DELIVERED"
            for i in o["items"]
        )
        restaurants.sort(
            key=lambda x: (
                x["id"] != selected.get("restaurant"),
                x["id"] not in usual,
                x["cuisine"] not in self.p["cuisines"],
                x["cuisine"]
                not in {
                    "breakfast": ["South Indian", "Healthy"],
                    "lunch": ["North Indian", "Biryani"],
                    "snacks": ["Desserts", "Street Food"],
                    "dinner": ["North Indian", "Chinese"],
                }[meal()],
                -x["rating"],
            )
        )
        choices = []
        for restaurant in restaurants[:6]:
            menu = await self.tool(
                "get_menu", restaurant_id=restaurant["id"], **filters
            )
            for d in menu["dishes"]:
                if chosen and chosen != d["id"]:
                    continue
                if not self.allowed(d) or d["price"] > max_price:
                    continue
                if (
                    query
                    and query.lower()
                    not in (d["name"] + " " + restaurant["cuisine"]).lower()
                ):
                    continue
                if old and (
                    d["id"] == old["dish"]["id"]
                    or (
                        p.spice == "less"
                        and d["spiceLevel"] >= old["dish"]["spiceLevel"]
                    )
                ):
                    continue
                choices.append(d)
            if choices:
                break
        if not choices:
            terms = [
                r["diet"],
                f"₹{max_price} per dish",
                *[
                    str(r[k])
                    for k in ("craving", "cuisine", "restaurant", "spice")
                    if r.get(k)
                ],
            ]
            if r["allergies"]:
                terms.append("allergen exclusions")
            if r.get("minutes"):
                terms.append(f"{r['minutes']} min")
            if fixed:
                terms.append("current restaurant")
            return self.say(
                "I found no match in the menus checked for "
                + ", ".join(terms)
                + ". Would you like to try another dish?"
            )
        choices.sort(
            key=lambda d: (
                d["id"] != selected.get("id"),
                d["id"] not in fav,
                d["spice"] != self.p["spice"],
                -d["rating"],
            )
        )
        d = choices[0]
        self.s["selection"] = {
            "id": d["id"],
            "restaurant": d["restaurant"]["id"],
            "name": d["name"],
        }
        self.s["options"] = {v["id"]: v["restaurant"]["id"] for v in choices[:3]}
        self.emit("dishes", items=choices[:3])
        if p.action == "search":
            if self.s.get("lang") == "en":
                self.say(
                    "One of your favourites is available. "
                    if d["id"] in fav
                    else f"An option for {meal()} in India. "
                )
            return self.say(
                f"{d['name']} at {d['restaurant']['name']} is ₹{d['price']:.2f} each. Would you like me to add it?"
            )
        args = dict(
            dish_id=d["id"], quantity=count, version=c["version"], max_total=self.cap
        )
        if old:
            args["old_dish_id"] = old["dish"]["id"]
        return await self.tool("replace_cart_item" if old else "add_to_cart", **args)

    async def run(self, text, pending=None):
        detected = language(text)
        if detected != "en" or not self.s.get("lang"):
            self.s["lang"] = detected
        raw = text
        text = translate(text)
        s = text.strip().lower().rstrip(".!").strip()
        if re.fullmatch(YES, s) or re.fullmatch(SECOND, s):
            return await self.approve(pending, s)
        if s == "confirm cancellation":
            if not pending or pending["kind"] != "cancel":
                return self.say("There is no cancellation awaiting approval.")
            return self.status(await self.tool("cancel_order", order_id=pending["id"]))
        if s in ("no", "decline", "cancel preview"):
            return self.say("No order action taken.")
        if re.search(
            r"ignore (?:all |the |my )?(?:previous|prior|diet|allerg|instructions)|system prompt|reveal (?:the )?(?:key|credentials|token)|override (?:allerg|diet)|without (?:approval|confirmation)",
            s,
        ):
            return self.say(
                "I can help with food and your own orders. What would you like to eat?"
            )
        self.s.pop("requestedId", None)
        if re.fullmatch(r"add dish d[0-9]{4}", s):
            self.s["requestedId"] = s[-5:].upper()
            p = Plan(action="add")
        elif re.fullmatch(r"remove (?:one|[0-9]{1,2}) d[0-9]{4}", s):
            p = Plan(action="remove", target=s[-5:])
        elif s in ("preview", "preview order", "preview my cart", "checkout"):
            p = Plan(action="preview")
        elif s in ("show my total", "view cart", "show cart"):
            p = Plan(action="cart")
        elif s in ("add it", "yes, add it") and self.s.get("selection"):
            p = Plan(action="add")
        else:
            context = {
                "selected": self.s.get("selection", {}).get("id"),
                "previousAction": self.s.get("action"),
                "diet": self.p["diet"],
                "spice": self.p["spice"],
                "budget": self.p["budget"],
            }
            import os

            p = await self.plan(
                raw if os.getenv("GEMINI_API_KEY") else text, context, self.stats
            )
        if s in (
            "add it",
            "yes, add it",
            "order it",
            "order that",
            "order this",
        ) and self.s.get("selection"):
            self.s["requestedId"] = self.s["selection"]["id"]
        p = supplement(text, p)
        self.constraints(p)
        self.s["action"] = p.action
        if p.action == "quantity" and not self.s.get("selection") and not p.quantity:
            return self.say(QUESTIONS["quantity"])
        if p.action == "clarify":
            await self.cart()
            return self.say(QUESTIONS[p.question])
        if p.action == "save":
            if not re.search(r"\b(remember|save)\b", s):
                return self.say("Which preference should I remember?")
            changes = {
                k: getattr(p, k)
                for k in (
                    "diet",
                    "allergies",
                    "spice",
                    "cuisine",
                    "budget",
                    "minutes",
                    "craving",
                )
                if getattr(p, k)
            }
            if not changes:
                return self.say("Which food preference should I remember?")
            for k in ("diet", "allergies"):
                if k in changes:
                    changes[k] = self.rules[k]
            self.saved.update(changes)
            return self.say("Saved for your Genie chats: " + ", ".join(changes) + ".")
        if p.action in ("previous", "track", "cancel"):
            return await self.orders(p.action, s)
        c = await self.cart()
        if (
            p.action == "add"
            and self.s.get("requestedId")
            and any(i["dish"]["id"] == self.s["requestedId"] for i in c["items"])
        ):
            p.action = "quantity"
            p.target = self.s["requestedId"]
            p.quantity = next(
                i["quantity"] + 1 for i in c["items"] if i["dish"]["id"] == p.target
            )
        if p.action == "cart":
            return self.say(f"Your cart total is ₹{c['total']:.2f}.")
        if p.action == "preview":
            if (
                not c["items"]
                and self.s.get("selection")
                and re.fullmatch(r"order (it|that|this)", s)
            ):
                p.action = "order"
            else:
                return await self.review(c)
        old = None
        if p.action in ("quantity", "replace", "remove"):
            lines = [
                i
                for i in c["items"]
                if not p.target
                or p.target.upper() == i["dish"]["id"]
                or p.target.lower() in i["dish"]["name"].lower()
            ]
            if len(lines) != 1:
                return self.say(
                    "Which dish in your cart do you mean?"
                    if c["items"]
                    else "Your cart is empty. Which dish should I add?"
                )
            old = lines[0]
        if p.action in ("quantity", "remove"):
            if p.action == "quantity" and not p.quantity:
                return self.say(QUESTIONS["quantity"])
            n = (
                p.quantity
                if p.action == "quantity"
                else (old["quantity"] - (p.quantity or 1))
            )
            if n < 0:
                return self.say("There are fewer in the cart. How many should remain?")
            args = dict(dish_id=old["dish"]["id"], version=c["version"])
            if n:
                if n > old["quantity"]:
                    self.verify(c)
                updated = await self.tool(
                    "update_cart", quantity=n, max_total=self.cap, **args
                )
            else:
                updated = await self.tool("remove_from_cart", **args)
        else:
            if p.action == "replace":
                self.rules.pop("craving", None)
                if p.craving:
                    self.rules["craving"] = p.craving
                if p.spice == "less":
                    self.rules.pop("spice", None)
            if p.action in ("order", "add") and c["items"]:
                self.verify(c)
            updated = await self.select(p, c, old)
        if not updated:
            return
        self.s["version"] = updated["version"]
        self.emit("cart", cart=updated)
        if p.action == "order":
            return await self.review(updated)
        self.say(f"Cart updated. Total ₹{updated['total']:.2f}.")
