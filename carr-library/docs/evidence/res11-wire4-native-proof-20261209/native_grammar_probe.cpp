#include "json-schema-to-grammar.h"
#include "llama-grammar.h"
#include "unicode.h"
#include <nlohmann/json.hpp>
#include <iostream>
#include <string>

int main() {
    using json = nlohmann::ordered_json;
    json input;
    std::cin >> input;
    const std::string rules = json_schema_to_grammar(input.at("schema"), true);
    auto * grammar = llama_grammar_init_impl(nullptr, rules.c_str(), "root", false,
                                           nullptr, 0, nullptr, 0);
    if (!grammar) return 2;
    const auto initial = llama_grammar_get_stacks(grammar);
    json results = json::array();
    size_t accepted = 0;
    for (const auto & row : input.at("cases")) {
        llama_grammar_get_stacks(grammar) = initial;
        bool matches = true;
        for (auto cpt : unicode_cpts_from_utf8(row.at("text").get<std::string>())) {
            llama_grammar_accept(grammar, cpt);
            if (llama_grammar_get_stacks(grammar).empty()) {
                matches = false;
                break;
            }
        }
        if (matches) {
            matches = false;
            for (const auto & stack : llama_grammar_get_stacks(grammar))
                if (stack.empty()) matches = true;
        }
        accepted += matches;
        results.push_back({{"id", row.at("id")}, {"accepted", matches}});
    }
    llama_grammar_free_impl(grammar);
    std::cout << json({{"case_count", results.size()}, {"accepted_count", accepted},
                      {"grammar_bytes", rules.size()}, {"results", results}}).dump() << '\n';
}
