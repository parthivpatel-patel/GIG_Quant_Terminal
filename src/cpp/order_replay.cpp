// Price-time order book replay with hypothetical passive orders. All arithmetic
// is integer, so results must equal gig.microstructure.order_replay's Python
// reference exactly. Order nodes are indexed by message row, which is also
// their time priority. One hypothetical order per side is alive at a time.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <functional>
#include <limits>
#include <map>
#include <unordered_map>
#include <vector>

namespace {
using i64 = std::int64_t;
constexpr i64 kNone = std::numeric_limits<i64>::min();
constexpr std::size_t kNil = std::numeric_limits<std::size_t>::max();
constexpr std::size_t kColumns = 17;
enum Kind : std::int8_t { kAdd = 0, kCancel = 1, kExecute = 2, kHidden = 3 };
enum Stat : std::size_t { sAdds, sCancels, sExecutes, sHidden, sUnknown, sExecuted, sHiddenVolume, sOutOfTurn, sAway, sCrossed,
                          sMostOrders, sOrders, sBid, sAsk, sSkipped, sUnfinished, sStats };

struct Node { i64 size, price; std::size_t before, after; std::int8_t side; };
struct Level { i64 size = 0; std::size_t head = kNil, tail = kNil; };
struct Probe { bool alive = false; std::size_t row = 0; i64 price = 0, ahead = 0, left = 0; };

struct Book {
    std::map<i64, Level, std::greater<i64>> bids;
    std::map<i64, Level> asks;
    i64 bid() const { return bids.empty() ? kNone : bids.begin()->first; }
    i64 ask() const { return asks.empty() ? kNone : asks.begin()->first; }
    bool open() const { return !bids.empty() && !asks.empty() && bids.begin()->first < asks.begin()->first; }
};

template <class Side> i64 depth_of(const Side &side, std::size_t levels) {
    i64 total = 0;
    for (auto it = side.begin(); it != side.end() && levels > 0; ++it, --levels) total += it->second.size;
    return total;
}
}  // namespace

extern "C" int gig_order_replay(
    std::size_t n, const i64 *time, const std::int8_t *kind, const i64 *identity, const std::int8_t *side, const i64 *price,
    const i64 *size, std::size_t levels, i64 first, i64 every, i64 horizon, i64 quantity,
    i64 *probes, std::size_t capacity, std::size_t *written, i64 *stats, std::size_t *bad_row) noexcept try {
    if (n == 0 || every <= 0 || horizon <= 0 || horizon > every || quantity <= 0 || levels == 0) return 1;
    Book book;
    std::vector<Node> nodes(n);
    std::unordered_map<i64, std::size_t> live;
    live.reserve(std::min<std::size_t>(n, 1u << 20));
    Probe probe[2];  // 0 buys at the bid, 1 sells at the ask
    std::fill(stats, stats + sStats, 0);
    *written = 0;
    i64 start = first, finish = 0;

    const auto fill = [&](int which, i64 amount, i64 at) {
        Probe &p = probe[which];
        const i64 taken = std::min(p.left, amount);
        if (taken <= 0) return;
        i64 *row = probes + p.row * kColumns;
        if (row[13] == 0) row[14] = at;
        p.left -= taken;
        row[13] += taken;
        if (p.left == 0) row[15] = at;
    };
    const auto close = [&]() {
        for (Probe &p : probe) {
            i64 *row = probes + p.row * kColumns;
            row[11] = book.bid(); row[12] = book.ask(); row[16] = p.ahead;
            p.alive = false;
        }
    };
    const auto open = [&](std::size_t next) -> bool {
        if (!book.open()) { ++stats[sSkipped]; return true; }
        if (*written + 2 > capacity) return false;
        const Level &bid = book.bids.begin()->second, &ask = book.asks.begin()->second;
        const i64 near_bid = depth_of(book.bids, levels), near_ask = depth_of(book.asks, levels);
        for (int which = 0; which < 2; ++which) {
            Probe &p = probe[which];
            p = {true, *written, which == 0 ? book.bid() : book.ask(), which == 0 ? bid.size : ask.size, quantity};
            i64 *row = probes + *written * kColumns;
            const i64 values[kColumns] = {start, which, p.price, p.ahead, which == 0 ? ask.size : bid.size, near_bid, near_ask,
                                          book.bid(), book.ask(), static_cast<i64>(next), start + horizon, kNone, kNone, 0, kNone, kNone, 0};
            std::copy(values, values + kColumns, row);
            ++*written;
        }
        finish = start + horizon;
        return true;
    };
    // Every boundary before `until` sees the book after all messages up to its own time.
    const auto advance = [&](i64 until, std::size_t next) -> bool {
        while (true) {
            if (probe[0].alive && finish <= start) {
                if (finish >= until) return true;
                close();
            } else {
                if (start >= until) return true;
                if (!open(next)) return false;
                start += every;
            }
        }
    };
    const auto drop = [&](auto &levels_of, Node &node, i64 amount) {
        const auto found = levels_of.find(node.price);
        Level &level = found->second;
        node.size -= amount;
        level.size -= amount;
        if (node.size > 0) return false;
        (node.before == kNil ? level.head : nodes[node.before].after) = node.after;
        (node.after == kNil ? level.tail : nodes[node.after].before) = node.before;
        if (level.head == kNil) levels_of.erase(found);
        return true;
    };

    for (std::size_t i = 0; i < n; ++i) {
        *bad_row = i;
        if (i > 0 && time[i] < time[i - 1]) return 2;
        if (!advance(time[i], i)) return 3;
        const i64 amount = size[i];
        if (amount <= 0 || (side[i] != 0 && side[i] != 1)) return 4;
        if (kind[i] == kHidden) { ++stats[sHidden]; stats[sHiddenVolume] += amount; continue; }
        if (kind[i] == kAdd) {
            if (!live.emplace(identity[i], i).second) return 5;
            nodes[i] = {amount, price[i], kNil, kNil, side[i]};
            const auto place = [&](auto &levels_of) {
                Level &level = levels_of[price[i]];
                level.size += amount;
                nodes[i].before = level.tail;
                (level.tail == kNil ? level.head : nodes[level.tail].after) = i;
                level.tail = i;
            };
            if (side[i] == 0) place(book.bids); else place(book.asks);
            // An order resting at or through the hypothetical price would have met it first.
            Probe &facing = probe[1 - side[i]];
            if (facing.alive && (side[i] == 1 ? price[i] <= facing.price : price[i] >= facing.price)) fill(1 - side[i], amount, time[i]);
            ++stats[sAdds];
            if (!book.bids.empty() && !book.asks.empty() && !book.open()) ++stats[sCrossed];
            stats[sMostOrders] = std::max(stats[sMostOrders], static_cast<i64>(live.size()));
            continue;
        }
        if (kind[i] != kCancel && kind[i] != kExecute) return 4;
        const bool executed = kind[i] == kExecute;
        ++stats[executed ? sExecutes : sCancels];
        if (executed) stats[sExecuted] += amount;
        const auto found = live.find(identity[i]);
        if (found == live.end()) {
            // Rested before the record began. Only an execution through the price says anything about a later order.
            ++stats[sUnknown];
            Probe &p = probe[side[i]];
            if (executed && p.alive && (side[i] == 0 ? price[i] < p.price : price[i] > p.price)) fill(side[i], amount, time[i]);
            continue;
        }
        const std::size_t place = found->second;
        Node &node = nodes[place];
        if (node.side != side[i] || node.price != price[i]) return 6;
        if (amount > node.size) return 7;
        Probe &p = probe[side[i]];
        if (executed) {
            const i64 best = side[i] == 0 ? book.bid() : book.ask();
            if (best != node.price) ++stats[sAway];
            const std::size_t head = side[i] == 0 ? book.bids.find(node.price)->second.head : book.asks.find(node.price)->second.head;
            if (head != place) ++stats[sOutOfTurn];
        }
        if (p.alive) {
            const bool level = node.price == p.price;
            const bool earlier = place < static_cast<std::size_t>(probes[p.row * kColumns + 9]);
            if (level && earlier) p.ahead -= amount;
            else if (executed && (level || (side[i] == 0 ? node.price < p.price : node.price > p.price))) fill(side[i], amount, time[i]);
        }
        const bool gone = side[i] == 0 ? drop(book.bids, node, amount) : drop(book.asks, node, amount);
        if (gone) live.erase(found);
    }
    if (time[n - 1] < std::numeric_limits<i64>::max() && !advance(time[n - 1] + 1, n)) return 3;
    if (probe[0].alive) { *written -= 2; stats[sUnfinished] = 1; }
    stats[sOrders] = static_cast<i64>(live.size());
    stats[sBid] = book.bid();
    stats[sAsk] = book.ask();
    return 0;
} catch (const std::exception &) {
    return 8;
}
