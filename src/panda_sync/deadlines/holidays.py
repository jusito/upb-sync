"""Gesetzliche Feiertage in NRW; Werktag bedeutet hier Montag bis Freitag."""
from datetime import date, timedelta


def holidays(year):
    # Gregorianische Osterformel (Meeus/Jones/Butcher).
    a=year%19; b=year//100; c=year%100; d=b//4; e=b%4
    f=(b+8)//25; g=(b-f+1)//3; h=(19*a+b-d-g+15)%30
    i=c//4; k=c%4; l=(32+2*e+2*i-h-k)%7; m=(a+11*h+22*l)//451
    month=(h+l-7*m+114)//31; tag=(h+l-7*m+114)%31+1
    easter=date(year,month,tag)
    return {date(year,mo,t) for mo,t in [(1,1),(5,1),(10,3),(11,1),(12,25),(12,26)]} | {
        easter+timedelta(days=n) for n in (-2,1,39,50,60)}


def next_workday(date_value):
    while date_value.weekday()>=5 or date_value in holidays(date_value.year):
        date_value+=timedelta(days=1)
    return date_value
