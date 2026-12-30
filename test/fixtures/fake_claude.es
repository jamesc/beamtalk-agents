#!/usr/bin/env escript
%% Copyright 2026 James Casey
%% SPDX-License-Identifier: Apache-2.0
%%
%% A fake `claude` CLI, set up by fake_claude.bt through script.json (next to
%% this file). Like the real one (2.1.354) it prints nothing of its own accord:
%% it answers an `initialize` control request, and prints its turn lines at
%% each user message (its steered lines at one with a uuid, its takenBack lines at a
%% request to drop one), its probe lines at `/cost`, its answered lines at each answer it gets, and its next
%% status at each `mcp_status` request. Records argv.txt, env.txt, mcp.txt, pid.txt
%% and stdin.txt in its directory.

main(Args) ->
    Dir = filename:dirname(escript:script_name()),
    ok = file:write_file(filename:join(Dir, "argv.txt"), [[A, $\n] || A <- Args]),
    ok = file:write_file(filename:join(Dir, "env.txt"),
                         unicode:characters_to_binary([[V, $\n] || V <- os:getenv()])),
    record_mcp(Dir, Args),
    {ok, Bin} = file:read_file(filename:join(Dir, "script.json")),
    Script = json:decode(Bin),
    ok = file:write_file(filename:join(Dir, "pid.txt"), os:getpid()),
    %% Out of this one's process group, and with nobody waiting for it.
    [os:cmd(unicode:characters_to_list(C)) || C <- maps:get(<<"leaves">>, Script)],
    io:put_chars(standard_error, [[L, $\n] || L <- maps:get(<<"stderr">>, Script)]),
    print(maps:get(<<"boot">>, Script)),
    case maps:get(<<"exit">>, Script) of
        null ->
            loop(filename:join(Dir, "stdin.txt"), Script#{ids => []});
        Code ->
            %% init:stop flushes stdout; halt may not.
            init:stop(Code),
            timer:sleep(infinity)
    end.

loop(Out, Script) ->
    case io:get_line('') of
        eof -> ok;
        {error, _} -> ok;
        Line ->
            Bin = unicode:characters_to_binary(Line),
            ok = file:write_file(Out, Bin, [append]),
            loop(Out, answer_status(json:decode(Bin), Script))
    end.

answer_status(#{<<"request_id">> := Id, <<"request">> := #{<<"subtype">> := <<"mcp_status">>}},
              #{<<"mcpStatus">> := [Next | Later]} = Script) ->
    respond(Next#{<<"request_id">> => Id}),
    Script#{<<"mcpStatus">> := Later};
answer_status(#{<<"type">> := <<"user">>, <<"uuid">> := Id},
              #{<<"steered">> := [Next | Later], ids := Before} = Script) ->
    Ids = Before ++ [Id],
    print(named(Next, Ids)),
    Script#{<<"steered">> := Later, ids := Ids};
answer_status(#{<<"request">> := #{<<"subtype">> := <<"cancel_async_message">>}},
              #{<<"takenBack">> := Lines, ids := Ids} = Script) ->
    print(named(Lines, Ids)),
    Script;
answer_status(#{<<"type">> := <<"control_response">>},
              #{<<"answered">> := Lines, ids := Ids} = Script) ->
    print(named(Lines, Ids)),
    Script;
answer_status(Message, Script) ->
    answer(Message, Script),
    Script.

answer(#{<<"type">> := <<"control_request">>, <<"request_id">> := Id,
         <<"request">> := #{<<"subtype">> := <<"initialize">>}}, Script) ->
    case maps:get(<<"initialize">>, Script) of
        <<"success">> ->
            respond(#{subtype => success, request_id => Id,
                      response => #{account => #{email => <<"PLANTED_ACCOUNT">>}}});
        <<"error">> ->
            respond(#{subtype => error, request_id => Id, error => <<"PLANTED_ERROR">>});
        <<"none">> ->
            ok
    end;
answer(#{<<"type">> := <<"user">>, <<"message">> := #{<<"content">> := <<"/cost">>}}, Script) ->
    print(maps:get(<<"probe">>, Script));
answer(#{<<"type">> := <<"user">>}, Script) ->
    print(maps:get(<<"turn">>, Script));
answer(_, _) ->
    ok.

%% `%1%` in a line is the uuid of the first message that had one, and so on.
named(Lines, Ids) ->
    Numbered = lists:enumerate(Ids),
    [lists:foldl(fun({N, Id}, L) ->
                     binary:replace(L, <<"%", (integer_to_binary(N))/binary, "%">>, Id, [global])
                 end, Line, Numbered) || Line <- Lines].

respond(Response) ->
    print([iolist_to_binary(json:encode(#{type => control_response, response => Response}))]).

print(Lines) ->
    io:put_chars([[L, $\n] || L <- Lines]).

record_mcp(Dir, ["--mcp-config", Path | _]) ->
    {ok, Json} = file:read_file(Path),
    {ok, Info} = file:read_file_info(Path),
    Mode = element(8, Info) band 8#777,
    ok = file:write_file(filename:join(Dir, "mcp.txt"), io_lib:format("mode=~.8B ~s", [Mode, Json]));
record_mcp(Dir, [_ | Rest]) -> record_mcp(Dir, Rest);
record_mcp(_, []) -> ok.
