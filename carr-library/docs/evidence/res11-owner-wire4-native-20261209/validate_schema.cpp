#include "llama-grammar.h"
#include "json-schema-to-grammar.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>

using json = nlohmann::ordered_json;

int main(int argc, char **argv) {
    if (argc != 2) throw std::runtime_error("provide cases JSON path");
    std::ifstream input(argv[1]);
    json cases = json::parse(input);
    int failures = 0;
    for (const auto &test : cases) {
        const auto grammar_text = json_schema_to_grammar(test["schema"], true);
        auto *grammar = llama_grammar_init_impl(nullptr, grammar_text.c_str(), "root",
                                                false, nullptr, 0, nullptr, 0);
        if (!grammar) throw std::runtime_error("actual b6000 grammar rejected schema");
        bool accepted = false;
        try {
            llama_grammar_accept_str(*grammar, test["document"].get<std::string>());
            const auto &stacks = llama_grammar_get_stacks(grammar);
            accepted = std::any_of(stacks.begin(), stacks.end(),
                                  [](const auto &stack) { return stack.empty(); });
        } catch (const std::runtime_error &) {
            accepted = false;
        }
        llama_grammar_free_impl(grammar);
        bool pass = accepted == test["expected"].get<bool>();
        failures += !pass;
        std::cout << json{{"case", test["id"]}, {"accepted", accepted},
                          {"expected", test["expected"]}, {"pass", pass}}.dump() << '\n';
    }
    return failures ? 1 : 0;
}
