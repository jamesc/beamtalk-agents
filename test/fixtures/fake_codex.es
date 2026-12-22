#!/usr/bin/env escript
%% Copyright 2026 James Casey
%% SPDX-License-Identifier: Apache-2.0
%%
%% A stand-in for `codex app-server`, set up by fake_codex.bt through
%% script.json (next to this file). Records stdin.txt in its directory.

main(_) ->
    Dir = filename:dirname(escript:script_name()),
    {ok, Bin} = file:read_file(filename:join(Dir, "script.json")),
    loop(Dir, json:decode(Bin)).

loop(Dir, Script) ->
    case receive_message(Dir) of
        eof -> ok;
        Message ->
            answer(Message, Dir, Script),
            loop(Dir, Script)
    end.

receive_message(Dir) ->
    case io:get_line('') of
        eof -> eof;
        {error, _} -> eof;
        Line ->
            Bin = unicode:characters_to_binary(Line),
            ok = file:write_file(filename:join(Dir, "stdin.txt"), Bin, [append]),
            json:decode(Bin)
    end.

answer(#{<<"method">> := <<"initialize">>, <<"id">> := Id}, _, #{<<"home">> := null}) ->
    print(#{id => Id, result => #{}});
answer(#{<<"method">> := <<"initialize">>, <<"id">> := Id}, _, #{<<"home">> := Home}) ->
    print(#{id => Id, result => #{codexHome => Home}});
answer(#{<<"method">> := <<"config/read">>, <<"id">> := Id}, _, #{<<"config">> := <<"error">>}) ->
    print(#{id => Id, error => #{code => -32600, message => <<"unknown variant `config/read`">>}});
answer(#{<<"method">> := <<"config/read">>, <<"id">> := Id}, _, #{<<"config">> := Config}) ->
    print(#{id => Id, result => #{config => Config}});
answer(#{<<"method">> := <<"thread/", _/binary>>, <<"id">> := Id, <<"params">> := Params}, _,
       #{<<"thread">> := Changes}) ->
    Result = #{<<"thread">> => #{<<"id">> => <<"thread-1">>},
               <<"sandbox">> => #{<<"type">> => <<"readOnly">>, <<"networkAccess">> => false},
               <<"approvalPolicy">> => maps:get(<<"approvalPolicy">>, Params, <<"on-request">>),
               <<"approvalsReviewer">> => <<"user">>},
    print(#{id => Id, result => maps:merge(Result, Changes)});
answer(#{<<"method">> := <<"turn/start">>, <<"id">> := Id}, Dir,
       #{<<"early">> := Early, <<"turn">> := Turn}) ->
    send(Early, Dir),
    print(#{id => Id, result => #{turn => #{id => <<"turn-1">>}}}),
    send(Turn, Dir),
    print(#{method => <<"turn/completed">>, params => #{turn => #{status => completed}}});
answer(_, _, _) ->
    ok.

send(Messages, Dir) ->
    lists:foreach(
        fun(Message) ->
            print(Message),
            case Message of
                #{<<"id">> := _} -> receive_message(Dir);
                _ -> ok
            end
        end,
        Messages).

print(Message) ->
    io:put_chars([json:encode(Message), $\n]).
