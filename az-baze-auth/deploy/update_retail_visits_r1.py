#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-p;vi+0;Kw&<^L+I0`fgr;RDlce(S%vEGL(Wxx?NOB&vy|5^evRO+cOHzI`ll$#=KL8S>=p-}u%xzaK5(GAYjs3<3`sJtGkAp?>;HHm1b&a1c>EB_T7yf!}_{MFR#o>A{j8{pv3<Dzz{a`PN*N?_3T8H^#UW6Otxe+IOaai0Z+3h|&h7aM=fNx8LvGB7j3N!aIo`!#Hqb$sgQ50_<jCHig!{svBq^>bej5Lex{30}Be-q}ZzYHCN!3Rc>`EeeFabaxZsBnxVGd9T<UgIzf!ocN0U&hfUO|rsR7LO_P;^#)+kuUDHh}Mn~W?7s-``j_owO_!THq^^yyj=TvZuGM2{wB5h?yShR%VL{_cK0$i;2*Jy!gY`f@4_<u?Amnt?ow={xUe0|Oj3TAuYq4|H^Q&#yn0y`FKWeCm+@(D_UqtS4F21DeHr&gqsd3F^YD7LT6N%`%Qy&E#$Y-fPpsJPW+99zHaZXR>96?R_=gd5orssrQUeC;F1^0nKOT*&aT15lHV*~O-<xOK&@OAKN~X3RdEy?LPquJnHJEQyxPT2pv3H^7_2TgAXr~&iJ67|s(p?e-BHe{2Nk%~3WPKM3B!ve2<&B?-v<|<uncg3aX}7a%yAFjP1On*Oe{6KaBXp`6sr4<3;NfgC9M1<+i>b!052^wFyTe&0e$YCII#{aq{ketf(9gpkfTwCIkVq;FFIo`|xoNg6*4B$R&Vkdxf9=0`oo?nwd1y>#gDguj;Fs&LU{bMc#~e?@c<@o2O@|+5rX-tX@!&OS!Xj$7%kJU?dG|pAp8|tNn~-}jXM=u!a(X6)<KbMvjJ*y&ApHZXEnIkKxk+gjPKYf%8kIZf_4|XFld%K}yc2(&m%L4|K&B-?MaWKN*>>Z7kItx1H;k7_5L&ifHOBdDH-GDBeaK=ph}L<YkAEFcK90rg^Q;f(5$1F3z^(&fF;JBOiFuL=pB>m1V8F(X;Ma(9LMtM~2w~1fwZH_)dzxk~SPO?m524a_U_#CTLWb`Qt>eIBeb!k;AMHyxJs%C^yq=rzkQbSi>8OjJdk6ehWRDvDekL{H7dP0{*!YjeA~cdTj6pAfC^zo2sEFcgkolmciYSRmQ-CCom-OoDpeEw1H-B${@&g2A8(8^DwIR$L-Zy>}8)=wrqM|@GQ#QxmBsBm6u0i-37OH_THk||32x06OrgLc94FbTXtF_N<lH8q$kJHI`^x2{3>G8)YKlP`B-kcxj)AMnkAA4tKgYj__CeZ-UzZ#NMV=ywO)GiKoN`LH%4O9!yQzNz;q*eeo0dxBWEE1?q6Gn4-b}}3dOppXSqz$#Z-yH~4!vFN17QlPAo@vTa9P$dPr3;N!`J^6Ry{roH8G1{o!Zuz<@vZy;7+FZv!awCZ_OZDQqKyAy`3B#pt!$Y;Zs=A1LdoVfP6GZ5Z_Aqvysh*fC{+(IhnwU+#&`T#>u=N;eqS8Q0(e-fhb^)U|ILjR|3U+Li18^8iw9f}V_iP2$|oS&<Svxo^_P|Y!q(GP|2Z_$=q@QlmVmgxWe`Oc0+&G>!Sz--7Q@dniC57zJgD+CTHZ2Dku$Bp{0I=d0w-<b9Mm=lAg~MX)DO-CRy|ZdWGn*cI9wLSA_Bf#M_~TNhQC~fX(4}J%G#+9tCfdwP$cxT$*=hrA2NVnJ-~02h;0U<0f)Cut5+~7!>oGE!fWg@Gg7cPmm!#>$ui7yakmjDTf#fQQLqXGFvKd5&)BKRqw5$X$ZZ5uDERL+{VdWIn9z@)L6JcPJd*eaWh<W-gr$2wO=A98p(z&?fb#&PF<9B!O90Bc2-Vvk+obRjvU(6OsFe@mK3YAJg00>*eg-QPZeYN~T0mfVn63Qn8fQYwy?7KiAPrFi6l8>pBB@G%H{Cp4gVMI^Vvx8CWErt=x75O=h*94ylNZi(Ou5ML#FPLJie2GRF(^Dr-h`);*J}cb6hip0TyOIT=*kc7qCCkS4ID~t07hW}1F+*GL@v-}=o&L5#6Z>n6`})M5LQ^1pfbpf#TGc#kHOElL#hCbfvPZqD8D6T1Ac|3gkkFD3IUr+?j2}S?+|rCO;I+@I@GuJ_mt;o(mPi656}ki%wxC3o+DUXOZp68F0i8jIJpZgK*x1y0R3$A(Afhew@C|doPbsRYacxd1JJbrKQG5gr%CQFfbdWS=f*x@9=HYg#yEa!<guUTH%XxY0t#Wlc%cEMy!POBF(!R|Wzdnt`r!kx9<mWo<{deVgedmu7yvkHe*g`JFC+r|XbnCZn73EbUI4~|w+hXc$>eT2Yk#u{{4Quwq;?C94#L5{2}4<gd$OMGXgc{HnkMcfuR0yuc68W81A^85)A0RmakIBf(nmK~DEO%78^DOzbvRV8J5a1;H`+4$=#9B#w>2Vrr@3_9%l3?Hmwznz);j^?doXw8>ul2hRm|pqo70`aL=QqS`*$FokB6VW1yQc65;V>#Mp;73tl2<yGm-7uRc!6rCs9sra=Z+!%t3D*QMFtrz%W^(cDRQ6H-1i*PX<B@YnkAJ%leJ#iWFTxh2>`<s8s<Wg*r?+Oc<I7cO3)pBhXnPgB>Mi&2^D4XM^dfdLB=}OR&3bT|YOwY*<T}cI9QM>aAjCIGc=m^WkJH#*;aCaFY*%V}Jw_*!?|;VoNnv@P0Nvgc&Fp;Ar3<wxJDwg*p@^Aqs~8%o@qd_fc_UNcL#bBnW=s4#do=TN9Hj7lB$J85dmN{LaXMfR4pU4{X#@QU(i83JzDwB&(e}T|Y-#z_Op4e+M-idRbyRP@qRZklKQUi@IxDgeaOvgZ|t&fYvK8V{X8~vKkT^s+UyrlVkk!u+AR@sAEu8wYXbv8$?CrgQSlSYXdnmzX{P!T7oiM-hig@Q@}7q&9o>SNh3*V?Cs2NP_RbVI0|DKuGjmYPDjQyI82%Jj}SPRAh&?`JlrgxUv!AdQb1O|-GmwGgv%HtIv51k;0hTN9Akv$(<TfeG$^WZQYQ&muV9<KeFSD5PAEKuw2^@GXrP{<k;51pvAZa7{)|%mrebm*72Fw5--;4fLbbao)VO>i0wy6UM7rewUAE?k4f%;1C{&3h=+JnZdi>EXNAQu~<>y8ts_e<ZyT3*03I0;47NwAGij{9ytLOn-o-(MnGf%r}CVRB<aJ{nY?4gM?{OTs#!fArCyXw=f@Ip7f+nhOfRP|4@ph5>{N21uzmiWuD7PLJwG?mLBQdzVHjlZU%r$=4_-5vRklqBg`HI>6~K-k%>g5lF>_DRh8)84%QUi7B@_rnhZG47oXKv4Ym`EXiEiF$a&Ae^z82ZB`fqlSthuRDLe1!Oj6Uwdnyq4uVAE4!={Q#-<)Z@`xjCEc<~BaqvY%+DSLg7Opz)~Y^1;$Dr^TWQ;q6s{YWPjH~@(JMLfqm(n2eRS`F2Lnd@h1okWue^i97h2I<EHb^`!LvgXisig$yq0;n?YulV#J?};?~9P0JJs`xUrbxV<=U&A8r<@)TDebuJEmj;zwo_E@X&yBAEt^Q?4zuj6I${@2~hsbAW*^rGP2r4T_Pb5=Sz||tIb(`l~d;$7e6-Rt9l3j>ck~sqWWXi1)e-;^j)o`#4i~8z2A(tz263C!}wZMO$LSb<c1S^1>1#mu|W}>=b$md2Xtf~jp8QM0OrXy19u#!zW`S+CVvDl>##-PqfxlW>eN70PFe=^Iyfc(_!w0Ym@@{rkWly0*lY_@f5u%D-W%-VW{v?26jN{$S^^{f$#u};$(uV&zvmQO1b-&OZK@C`5}g}qW6+k80|wCbHH9N7n6U7dx0mrMOE%;`fzPJc;|yNq7noE?;UD=)y#oyR`zM8Nsp3tsS-Yv9<ru!;y6@+wqcbXzb+*|WJwvLcDnS|AabVJ{$(zRq4qiJ{PyCUu%UQ~Wx{T#aT<`(W0kqV6e>$8G`@IoRI9XF3P6dO1xbbjzac~76rjyB>%gy~HE%yCC_ZI%2;T~cc1ushtuq1xxz(KP39n?A&NJG{$pCh{6V7p0k3qCs`7$sRK{CpWj9LWb4BBO{(&W4(^T5t0kWwc=zG9F=pMH4ui{JIoTa@zrl+q4JPl#`=yzh|BfPAAjPqCc992f!nh>yd{AI>Wg~qa}wPF_9NR6qjbGP!ir#)lrXFX74xT7;*d-?BM-7Kih|uQ>fZURFQRBIYYP39kN#m1jufaTTd(4ThfojLANj@KPz%%9joja`tAKDv`6?mJRXea0=z|Pr$M`8Z416r7~e%%5?|b2d3VZOSeL_+7E)DBo9C7Hq>KDyv)KTA@wxbQ@EMyk*SSS<8^+=$e6U^|KHYTkaXgrc!6~=}s0L6fp-=)cB#ZkVOyd6y!e^6$UW;N7no(drJ&xfVtOp=$1Vzhre}Au*%gwe=w}kN{Qir|KOiiQ00?a1}f%t%;_t5BYfuI#Okd#nvz~E4gSRGsf3&)_jb|oNKuPC5!h8yJq!w6skwnEr#QF?Y~NxEHA%>5=Tcju*)J$`E}LLkIY2?<#4Bj6-Gt^;+VTmj>-Pf_^G8xZK=7!)^At^%ws$Dh)arM7g@07edeL|K`HIqfC#_ohoH5tS{y|92k`rimpc+B;oXSc1T+Zx0;n9nw2EETJ)m{$q(V^(gMGC<%B66iYce?xWc=jNe6F0Y*62w~w%>X1DW)$^$){_THWL$gL820juJ%lv2clqo<&q_vPuh6n-H&tw|}s)gn*U*okd_t^9!vh8hB)W`eqS;e!}{268`lo;|z0#|OK%ch_Iz9wb=;NKjHg9~lX}Wd;p9$M`FLjWT^xF0XCep;OCQDL_7`voT@`<b!r7g(qqE&H?ebTmy5**GBB4Nk#F+I7h0|;E_-VMqTA8&0Wr<v5_ld*d-ntUI|b4!i1#+j%Hg)|GsRlc>_<4+CRRq4fkQW<4}BWg(S_@8Of_JudJi#z+VT`@n9s%kc*`6IP+98QR$1z#wy21i#_ufsrpgl^v;imDBK&coi8TtOXp@c&KzP$_Ku*y1X(%+|IH~Qn0gVdx=?#Kh*SMDhN}dSx+ZMkGsTWD^b0j`wS__)d{df#a`xH$YS%m*EuO>WdVr_I#gQ^XYT+ODn4G$wdIpmH#ME&_D4M<!dNuE?H=7+9A1BjaXYU7~89$wlgd8SL;>egxhwp~t-bjFz)<0*A9)U3|a0^#_1p93;Gwaq8bD5@#nDSh)LZ&M$8<{jWWL*3o6EXPIAF=U#e*=FC;?G9~$X_E1Kk{Y)NP3NZWoDS9)!g7nr&25+J~@C0081^Rb{td|fNM-c8Xk2kWyWCeX*dIOKg?5D)sVe}WXp~yv@VAha~7MPJir62W{*?BBnt2`ws97sJ`A+I5Csa=HC6@FKQX|C*~)E<2zL>|^8?}xcw>b(KmyPpk14`hJhFBpL!`dvA+yzR=Sn$aK(jarPi`|P`bZWb5Hc99AmPn&LrgHv&2C2%-OBPII2PiOk^*vvlvgKt{ra`@%mI@@tb(?v4OKS&!>G1K$U3YQBSkbsB-+UdTEl+9oys2g$5|!ob#gD{R(me<a~ctOj-gu^dl)Ch3CuSjE8T&&-Z3!N5-8!3id1B<9?{Rkmc$7idl$RNyDF1WY66#B1sutMs<F2q<MKp)jyX`oN;GEC0y}6Uk@&Jrr&2rk$KDMGmFwMHr#kjZrtJgrB1~dRLBQrj?nt;5*GMA{L-Rxk`y4aI1uXpA&=`Dj%N;>->XA~qnh$?+Y&<veY7bRy=*dmx1ULRMLQL!^BfJ_#ua<Ek!$3<pR!TTf4r0^uQI+;E#03oLvz)f8(5s*wSC0U@^jwiTzWu9Y&R>x8DRqj|gld6Df=PQwb@E7gGPI;S!OPSo4eFULZ4?vS6kT+foc!^;8frM`6S}MIdcC2zaAsa~_I~mAR##tM9DX&OvOVoN?Q$dTHSU%Y>$b214N_*f;igL}-QqJ$gUZo-QX4MpB@vdJ_K4#6b~=`$s&-h%laq;-3fRK*J3QYq@?B=80ms*ZhIr-aAKC4$Rd71?^MiJ<yYrAZ$1SXiGF^22%^#Xy1@UQV+{)!h*vx=T`W8sfByCV{lEN}GPmFL^b?~W097{rl5#lIlyV%@Eb7>#r&ikuipSKX9Yr9<(%k4}B$=o-eqIk{#VWM|haAyA-IH83^lGL*ZH~*)G9Qz;I>+F4NSiXks(!VEVT*?_4pQ&V#r?1qm9X&ifn@s0oIG)XWqtW0P)BDVN+5@FR)QZSW&cU+J!g~3iqNFCwmC7jtK1<}FFd_(~mETsNiJKjnkK|ly74O6B_Rny8?UuWVc@<`ypAA&0bT8A?lQ|pk_+!xs9mi}G6A5LBD`=ZS2)m?$9XO8J?~RX#$G!Q0_Ng%`rrO4VF}R$fb^#95<gE7&>w!%&I79PyR&&u*@7PFl5J@`d7|jmAMK(`|v)OR`PFt~e=e=p!b8RZPK<@EdN;9>~Nz|Nf$HY97cLI#?ImX1E@`>sMf({W_v*-Y=L1<u>91VY)tp#{)7z@lOl{dFA(Su@LLJAq_=U_WP^{<1^Gg~@3?2ZT=n%PDCI9fakL#yBc%|4Ik?+5c?pGPeHq{?I>0Sn;2XHqHeN#_NEND;^3{IhZ>lY38vz+HH;R21CZ7E2_i1oN@{GAC^t1zsaIa`_V=Z!n!3!|{AVNpHD@dA(}~#R&E7C<9&G_&KQbT=>BziXGmGaW>n$5Ny>5RnuX6ClG$&Y|}tK+Qx_8=zK7<{_fzv2b3`nPxj?cj@1k~wndTN*w4+KD5UdGZ`~O5qc`BchlZt93#(c$-ca2Y*rew1aMpW^q^2z~pdSCTZ5IScktO$0&=!c=fJ4<lcv@NwxrN9VQQ+k4ZtK`W3|&~Te9o=S@okE3gS-g?W~AAmPstrfvU`ejud2}J&a$hl4C7=vIh7F(U=K>~{P=z_9dPIelM!J?YjK_VK&|HGPkI)ICZ?J(H+`0M80ADkV1WR^O(t!w2Y_Unsa+4|EtAcr%C1B$PlkYnn;PF3$K_AQFwyydr>UV^PEwA=`?~=W(~zh)M#EnRMoqr`FB6GWAJ@NUePQX&rh}8=r|0@g<0P+k`>k-Ir9vbzvQ22AgwqiN+ydV3*Lrp;W}Yvx2dwR4um`jhkU-mx2_GrJO?3-|iy+w`1lTN~4O?=_05sU~w^1Ch8E>lW;e6jLd&EE8JI_r0$4yA|wVPySVj9hLm{F@3Y9F*!0u#b7sw!@$t<n}yT-Gr=@}IqyKk}c0)&apfmrxWFGQ#YO&Q*(74V{6@R+n%M$hbTgfU|O=hzqj_S;o7-&sQ}Y_DOs)wi)qIjxD<ikjjDk^6VLwJ6x@c_y-1EmvK8X-?l}WII8G{cFP$m18mU8VjHaskA{Mefkh1*?p18#TM(0RYxDwUM2)+cg(F8v1-wn#usBJn2hp-{(H=wgu%Ml-Ne8f@WoVP#hD})9B!T_StVrH12U7vVRYE1Aqx1sPM+f8akAsm<0d|FF-V{ZeclY&8t~LW(8kHBO6b4{xZI!avaSlBkN;MBPAnR#2ux5O67G>#3QCk<#nkINWFLY^FoAW~swLFOz3sQDVT@~(XOirmdpy#Dl!f6*BqCC#848nYwMKmJ2W#mtd59hw|Z$qKNlvZX_cx;;s9624O+C9G2afrBfGE3XBLWx);(ZWiiDG2J{rX@BV%zML;_%NIeF$HvRG8(>nKd<{Gphq3dj>S9%2W0YkEo0~oC17Z-L=Y|`49d!e$NZ{SXvulNNgTtkgCBx$UHG-$BQ#3|sIR+2ta*3nlqEn-P=j0_AgkYbR1TL?ARFdMei7GevD>R=nk!NUL_81oT=&gphc1}S%A5zM<G-Z2GMk)F`vbGGcQc^OIPlEF&f%-QgTp<Lz)tyc_`0@J=z^ssRz5{F%gxSdaxb?ifr4<8-HEQ_1W#J1k${yG!z@wXh#<k%Xqex@h%=!Ysl7$%a3t$!`RLspx-vp2*nhIB9c-1Rz$Uu*a45hC_%Q4b#Mxvt?0*Ii9>wROdptPlosZ_SSa!f-QNt_@1NS`wBDvgZ&c#0BFfb47!Ys#6#pablC+>(rpFG+vdfHT`ZME>`fW}5DtzkBwOb0?bbmanprKF8gX&{0N+HJ$&@B|B*=xFudMR`=@;tt%yqdfni#&TZ(=Mu`6%O7jG1ct*v1847Y+d2iq1V}xi^AA5u(10q-QKr^6r%aY6;6BWFn`v41%}I<{#TKS3|7L8rWheocJ6X^?U^D{*|Ixwi63{T}a0nKY+ocysKZiC}$cTl8;0@vNo5}QeFg4zOu0u6z=M74Y@-GZg8;0yUq7}eg$)`r}KiB)lf3VP>5_$Ls=8%H7Y(2B3zamGL8}Fu*^RwCr+6SdAC*UX-h-Yi*<SonjB?Bw2n}Ol+t%2USxPmusbHSR6bYuM2WH{DF3|NC#w;Y^zQ$4d6;%eZ$mLAx3(V9v3<;K;B#p}qjW^;hJOLwy4B?ui<0m>gjL9~v@dpCwN$`Tx(k46$QO!7aWW{Gbq0rxF;K<J!6J%=QEnHs@)ir!A(3zdUSQC2~gmVH!!@sk&vn`dz|mEE<CK^k1deCCBtyJYSn2_736U9p1zPM|hY>~Xl_5NfQ2TLq@(WAv1SlmKm#V;svdH(_>-GQKXvO#7-7n;0OXk$}QG)WdBj=i@#{(bU0yHAxZY9`a9Jfno_L&?BTS3ws2GYT?LF=@6rZGxMk?vQq>r06fuUI~4-OO3qX2S=!9E9ldY6+*ZPvVQJ*@yD}-s0OlfBnyP{>7x4+Y^=*3>?S{OYw;H#U+@D5`$R=BMp6roS=swiim#TUnvkT1cSlQ*8C~&%!2&>cSIOb_@+<P}TMZMNL8wxa&si8DIWjnm20i*4;AVUbwovKlbGkBKX&|-^ch^{KDAJ+I^zS{h`K}`aMkT!TdW8XpV29}pC%##7=rcx;#p;rb1%A`OqNU2Ih`Cn_~iT;r1;gb)rj?d4)-aravsK>p}6$YTH7C=Bh+`9X=rv$uqS8o0#Sv~o2ktAz2cRbHDbz8d`Opw+t9mBh`?Pmv_PHW;0WxLXy4YB9NZjp$H5e>Y{XAIgdZ)lqSyCXp<P2tx7<mH#IN9q}fH^&TA%dU!82ms?D*8FJA_6fe@ofqYc+%hXYXJRSN5K+lS#3)M*qndJgJ9sx7!^)8E5S;4a)$Na?yBn{j!XmH-^F~<?MpM0LspnDQ2k*i{AA&sSDpbr8`+4bDSX4E#YvE)fx`?6<827afU)xu^I~JJK6Hu_=hGZ{2=Qq@to)I+C=Ab_~eLI*+Z$J#kc$62Tc4p%+HECRi_(XsTg}81jmMRWEFtVH*w36&2@LkA=^mH+K@sw7$!p3A~;vlfpA!FMi+r8n~-iBdHT&m9Ok~FMXRdtOVi#G@a-i5}<2%Oy8W_x+?5uw*rk%VGDC%q(rOYTQ#faH_mXbvbY<v?>QQfGw=c)9YvfLj6FnLV1_e7mt&=J<GUf-ys(qbp!>RZW|L91m`;q<B{STM$?o%ZhaRJ>S9%z-ZeA_;p7N!BGF^fy>wuY-zTBVow}ALp88Umpp-bT|nqU6*GFyXPAy>*Mx|Rr{0^uc7%$GcOkDif#%L(ZD)s$oIvisr4%Y5M;2||uk{oe>G1&KA1=x@Vj>Kj2g!fsnk#-HoDxQXemd+dF$lRr{~Uxjjyd>r2KF+Z^2a!d(8DLQ>KN_VY#F>3IC1;v0EC&9Qvbq99Z_2mMkRFl#XNlV=8f5X?U;uze|cqg558)H=pCO9$3yV-df?#BME`wn{H}h)O$r(%pjz&yA)@-0kjb6=hM0&XO$*)WG*_w*MFxT0nsy>r9jh|uz+6q%MP~B^f~<R;CEHYB;1aAsvMN{*U+7=1+RDHKLiZv{E!zdR8uZXQ!03*t#r?D$vX?Kk=-+{M^y*Oi$`Qg}svWf#e>Iw?wB)W`rwTQ`T#yM-YTPy~fzE>YdKW>ZTl6Np0rse{BBNcr<?f-9WDM|Eo%!Hvs()j#g&(jB;O|l^r4GKe&|`~UM5)Xpw*QkEq}MO`Vl*6sIQf7<nEp=ug+lDndQJAp7g#dz_Y#bil<I}%&cMGOrCTr_zC@L_R&5C(pq+uMD{{Kh$O&5zgO|jKO&;nUdSDi40vU}*>;MdA^w^cPrMo+7BT(9yhwf@qkc5KA4OnHcL>DH*5I$X)1JdrGV^>q7SOAo02%)GC(XQ7fFYF`Qt`=DBi3)_4Z+xd7*krommu>9d0irO)wYEo6?#XzyX=4-h3GuIN36hoS5(O<DYwk8NrHM;c>5mF4){jbgEpNKb!I#X01`)1K6gQLezh_Z_XS&pc-EJOLOEhQ~I{~GqqQA+sK?YWd&6=rogi43j^oixd@3^GxpTA`%K&L-oB&41c2Q+dbo|@1&igqhdIg_-f6T433?LA|rP+H!3!MaUqHgd9dx}w}K&Mq<Szjy~&iM#n5DD<iYhgAf7%cM-=M64n_geoYx+|)(i?d?ViKKA<TZacY@Cb0Ki#^*s1H&<(VkzPIbZrfr048B~tj+RkDf`<1wqT-R#aOt`S28nTla32&I-HCd=4ap^QpTsZ8MiiD^MLHKz`zR_|<8oe$Rp|0X6_&HnWQ+a{3pKH#b76Z<_XqTHIhlL@n98SLLr&&)dLTZc1^AEhH3Oe>6Bf~u-vQmz@OQds$o{4T&^=Pz4#sm<)^5_3)Kqfs#sNPe%%UVPyBFmK&Xr7iLPe-tfHzuM=~;A~QsL%ix7BnDqwAYO<o-I$Sru`9meio?yVM%DNeYw;Riq{=Yw^XDl}#X%ytI;fr6=Gu8gSnM<&Q6U5E8OdwPhuwFCDn7hs96_SWnWcNVY|~EjY<c?Z;yX4EyvbhIX{@C@!T+t1wa+la^dK=G)$EK(<7g1=#xltA@Et%}tRnx821BE*f#Vo_AuEeuGmvXvlPDWih@@OW%$1QLB&qE<f8}J>92#^Q!U=U%u(o;X+9bbocPDZ<^q{FWxkI=pG)t{HnzhN*pw-e3iYAN%+fchFO&BM>@5#_8-H5xZI!%jSUM0FR#5pr|Gt!wDU0aGvH+qItr6ZuUrk5m!vCdAwYD9_?<alY6CQXIGSyhO3<OayLEW&uWg5d+?wFg-7M7rgf~ZqO)5viDy0jCs9!hZW94K$sc*w&rAN+VbqPjLo_7Ud0U%0a2gi$^f|iG-ol&SC_f_Fs6Y#K37MA(Uv>OT8bnuq%e5q8O`+JTTE8$sw#v~ul&DAj&t4#-?#Zf$fg@JXoErp%1pe3`jopT_dBnaiXm|ciC)eXB8?g|WL%pbL~{|QIv^8VT7W&Zp-J`mJ09hefBL+-HYOy+R}^1JZh`vq>8b({^KU$^YNgTs#91tr7|#{)>g4dz!^_H+Ew$W!9=E%SruAfeeMED|xARKe_ST%tm&V>?Y+5pn2eX4lxEAtDkUsH4n#t}Ea48Y-bo_9(&!y1xY@>RnX@2x{$vn`>TP#y}#5X<u{?Uv|pG*<EGT@6Fynsj5m=Av-RNSu$4)q}R|?Cya+FA8qocUd7Df$}muRM66`CK^XH6K$o_Js){vzhNm)pP%GbtfC8klGAJI7naxiEBKt7Z)s*abt1Ttflon#C12wVbC@;E617+n>!n6PeX_Lgu2v=SQT1)34+q0BXUafDQ4Py;pg;84M0-m>R19<{JbOZE1-FGENOAL@LukODudj+Lhm#nvTO|c@(c~bambBB-cK2Mn6DaN5epUBsdj|uV2FRGzTm3YfcWP|RzP7)Y}<Qz1s;w8{2GdI-71Se&HVuUgmFlR!HN@~{#g^)&`7p2Fm8Y%?9;i7yAGX_ScO#H#II2%ld6M07XYpHMPIyAh$m2_@#pBNM#G0J^Q3R~Q$`xE#u9d1(6%?Ef*9FU7ji~3oMDddh3fG|iN%WH5Pqt_ofd|pPL=i?+7JY5Pam~8Qi1-CpJs(h68P2a}mz!N*eQkK%ie$qtq*+iov`+HkK$`Y$@^mv}W3*?w`dqf&D;`n@uXD#>$1c<rn*n1iK1+w$;Yz6!-$_>Ti-e)lz%$r6L?fq>xc%?-|7dJgRw`CBAVl@8x;#Ng}?=WTU8}Z+Z?&~WGt>FXn)8D+x$B_5rsSE10D8@olaB}-=LD7XHJni7~qdq~dBxi|P_-dZh$wzTA9E^^ijPepIa{Go_rL8Y-2OT)Irwn5mpV`^K<dMR_@DdnL4i}#Hs1HIGJy7fNE6n12Tn4S>!VO0Ao-m)oSm<K-+xjgG-1aXXbk&vkEzjnbTXJOQYuf>y_vRHXkNTpb{GRvn^<nLcW{$&GFvx3PYlb*}KX|EG;=L2xeCkim$Mcy^aOI7OActaRrq<ndycGn`1chOW4^^F`%uSON#A%+bOosv!8d9p=crW|*F8z^KS3+#tu;(7WUs=XGc1Fb4bCd^;H-3yK;jy)!MY+6&dCOtt5+=*ao$HvvJ%|ceM)X4@Lme4(bTGrqo<VMA{=Jg3Ak<~b8~QeKczNT>eq>;xZhd}w$b3b*K{oz&f&<{{;;Q9(LT!@*yK~U~vAg)FFxied6==_rdm3Wa=4Q3;2{$gbP3~o<?UBGI`MaCpy>2kZ+veC*B1xUs+GxA<*gdc9GiwX{KZJ}W&rb(*1hOH(n#lN;>$!`QIJ}339{2W?w~FB5xh+AZ#9(vRi2?IBOsu4#qZl5JKlDb!cKO?i>K~HEyZ`49SRgjFKnl`W<ZG#5Dc8Fyr)VY+JEw-}Ej%wHi7llxDKJ)0J}6?$jXkD|bUzFSAEjV!Omf!;;T6T)hTfFoW-PJER^$MT(y#xH;0w4TxZc#8|No=6;P-8g;$Tw*(o>NHkGIrFgH8Zq1>JBYz-;1V9<byouDb*iSDKs{mn&l(=z~c}<w;Du{RyLrVBLZ{uvq}Sol4T1VVkP)_3Q3cGBU{dzIQzNC@+%fozLIX{WkLU7~Z&}ZEd<V=4?7SKIg=CzB=Z}I2n$6<NmM*t52uB#Q9k9^6s@Vcm)~ghQh+V02!v3(dEShDCLU=$`5aW=NqRQ)Tsf?8TT%f4^MHKm8<SawUs}Qu0?m{;%}V5nn+U|%do~*{$H_hhNZlq5sv_8r~`_H6}m!{AB3<k_Fi?buAZWOwo=c>RS**BpYlM#K`Reefct?_7(q81o86t08KrjU(%BNbA=*Pnznsu+JrLj9`>nJ0i@3bp^Y{L|dTu%l$<`e^#vmYqe!n(X=kNtyQ~mY-0)eQ%lK')))
HELPER="# AZ retail-only administrator records are sales, not medical visits.\n# Scope: authoritative automatic visit days from December 2026 onwards.\ndef _medical_visit_rows_r1(c, store, day, rows, links, known):\n    if day < '2026-12-01':\n        return rows\n    administrative = {'2688': 'старшийадминистратор', '2496': 'администраторы'}\n    candidates = {}\n    for row in rows:\n        d = row['data']\n        pid = d.get('provider_id')\n        expected = administrative.get(pid)\n        label = links.get(pid)\n        targets = known.get(label, set())\n        if (expected is None or not isinstance(label, str) or\n                re.sub(r'[\\W_]+', '', label.casefold()) != expected or\n                len(targets) != 1 or next(iter(targets))[0] != 'ignore' or\n                d.get('visit_kind') not in ('primary', 'repeat', 'consulted')):\n            continue\n        ids = {x for x in (row.get('external_id'), d.get('appointment_id')) if isinstance(x,str) and x}\n        if ids:\n            candidates[row['external_id']] = (pid, ids, [])\n    if not candidates:\n        return rows\n    sid = registered_stream(store, 'service_lines_v1')\n    if sid is None:\n        return rows\n    head = c.execute('SELECT h.full_snapshot_id FROM day_heads h JOIN snapshots s '\n                     'ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id '\n                     'WHERE h.stream_id=? AND h.day=? AND h.invalidated=0 '\n                     'AND h.full_snapshot_id=h.latest_snapshot_id AND s.coverage=? '\n                     'AND s.applied_at IS NOT NULL', (sid,day,v2.FULL)).fetchone()\n    if not head:\n        return rows\n    # An ambiguous appointment/visit ID can never justify an exclusion.\n    all_ids = Counter(x for row in rows for x in {row.get('external_id'),row['data'].get('appointment_id')} if isinstance(x,str) and x)\n    for item in snapshot_rows(c,sid,head[0],day):\n        data = item['data']\n        visit = data.get('visit_id')\n        for pid,ids,matched in candidates.values():\n            if visit in ids:\n                group = data.get('group_path')\n                matched.append(bool(data.get('provider_id') == pid and all_ids[visit] == 1 and\n                    data.get('report_date') == day and data.get('status') == 'posted' and\n                    data.get('line_kind') == 'retail' and isinstance(group,list) and group and\n                    isinstance(group[0],str) and group[0].strip().casefold() == 'сопутствующие товары'))\n    excluded = {i for i,(_,_,matched) in candidates.items() if matched and all(matched)}\n    return [row for row in rows if row['external_id'] not in excluded]\n"
import ast, re
MARKER = 'def _medical_visit_rows_r1('
OLD = 'candidate = _visit_day_projection(rows, day, policy["provider_links"], known)'
NEW = 'candidate = _visit_day_projection(_medical_visit_rows_r1(c, store, day, rows, policy["provider_links"], known), day, policy["provider_links"], known)'

def candidate(src, helper):
    if MARKER in src: raise RuntimeError('RETAIL_VISITS_ALREADY_INSTALLED')
    tree=ast.parse(src); matches=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='merge_completed_visits']
    if len(matches)!=1: raise RuntimeError('MERGE_FUNCTION_NOT_UNIQUE')
    fn=matches[0]; lines=src.splitlines(keepends=True); block=''.join(lines[fn.lineno-1:fn.end_lineno])
    if block.count(OLD)!=1 or src.count(OLD)!=1: raise RuntimeError('VISIT_CALL_CONTRACT_CHANGED')
    # Verify the original read-view boundary and that only one call is touched.
    for invariant in ('policy["activate_from"]','v2.finished_fact_days','full_snapshot_id=latest_snapshot_id','completed_visit_totals.overlay_counts'):
        if invariant not in block: raise RuntimeError('VISIT_MERGE_CONTRACT_CHANGED')
    changed=src[:sum(len(l) for l in lines[:fn.lineno-1])]+helper.rstrip()+'\n\n\n'+src[sum(len(l) for l in lines[:fn.lineno-1]):].replace(OLD,NEW,1)
    t=ast.parse(changed); oldf={n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,ast.FunctionDef)};newf={n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
    if set(newf)-set(oldf)!={'_medical_visit_rows_r1'} or set(oldf)-set(newf) or [n for n in oldf if oldf[n]!=newf[n]]!=['merge_completed_visits']:raise RuntimeError('PATCH_SCOPE_CHANGED')
    compile(changed,'ident_az_reports.py','exec');return changed

ROOT=pathlib.Path('/opt/az-baze-auth')
SERVICE='az-baze-auth.service'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def status():return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0
def verify(expected):
    for name,digest in expected.items():
        p=ROOT/name;need(p.is_file() and p.resolve()==p and sha(p)==digest,'RUNTIME_HASH_CHANGED '+name)
def health():
    import http.client
    for _ in range(25):
        c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
        try:
            if status():
                c.request('GET','/health',headers={'Host':'az-baze.ru'})
                if c.getresponse().status==200:return
        except (OSError,http.client.HTTPException):pass
        finally:c.close()
        time.sleep(1)
    raise RuntimeError('AZ_HEALTH_FAILED')
def audit(candidate_source):
    pid=int(subprocess.check_output(['systemctl','show',SERVICE,'-p','MainPID','--value'],text=True).strip())
    need(pid>1,'SERVICE_PID_MISSING')
    env=(pathlib.Path('/proc')/str(pid)/'environ').read_bytes();settings={}
    for entry in env.split(b'\0'):
        if b'=' not in entry:continue
        k,v=entry.split(b'=',1)
        if k.startswith((b'AZBAZE_',b'AZ_BAZE_',b'AZ_',b'IDENT_')):
            try:settings[k.decode()]=v.decode()
            except UnicodeError:pass
    del env
    dbpath=pathlib.Path(settings.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    need(dbpath.is_absolute() and dbpath.is_file(),'AUTH_DB_NOT_FOUND')
    uid=pwd.getpwnam('azadmin').pw_uid;gid=grp.getgrnam('www-data').gr_gid
    with tempfile.TemporaryDirectory(prefix='az-readonly-r6-') as tmp:
        d=pathlib.Path(tmp);os.chmod(d,0o700);dest=d/'auth-copy.db'
        src=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=10);out=sqlite3.connect(str(dest),timeout=10)
        try:src.execute('PRAGMA query_only=ON');src.backup(out)
        finally:out.close();src.close()
        os.chmod(dest,0o600);os.chown(dest,uid,gid)
        def write(p,b):
            p.write_bytes(b);os.chmod(p,0o600);os.chown(p,uid,gid)
        for name in ('sandbox.py','shadow.py','xlsx_memory.py'):write(d/name,PAYLOAD[name].encode())
        write(d/'candidate.py',candidate_source.encode());write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_RETAIL_SHADOW_BEGIN=INSTALLED_AND_MEMORY_CANDIDATE; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d)],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_RETAIL_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_RETAIL_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_RETAIL_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








def atomic_replace(path,content,st):
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.retail-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));os.fchown(f.fileno(),st.st_uid,st.st_gid)
            f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        dfd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(name):os.unlink(name)

def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    name='ident_az_reports.py';path=ROOT/name
    need(path.is_file() and path.resolve()==path,'PROJECTION_PATH_INVALID')
    original=path.read_bytes();st=path.stat();current=original.decode('utf-8');oldhash=hashlib.sha256(original).hexdigest()
    need('def _medical_visit_rows_r1(' not in current,'ALREADY_INSTALLED_NO_REAPPLY')
    # No externally assumed base hash: validate the exact installed call and
    # AST scope, then pin the actual bytes across the production-data preflight.
    source=candidate(current,HELPER);new=source.encode('utf-8');newhash=hashlib.sha256(new).hexdigest()
    print('BASE_SHA256 '+name+'='+oldhash,flush=True)
    protected={n:sha(ROOT/n) for n in ('az_readonly_access.py','report_storage.py','completed_visit_totals.py','ident_az_v2.py','cash_payments.py','server.py','app.py')}
    audit(source)
    verify({name:oldhash,**protected});health()
    print('AZ_RETAIL_VISITS_PREFLIGHT=PASS; REAL_SOURCE; AST_ONE_CALL; MONEY_VALUES_IDENTICAL; NO_PRODUCTION_WRITES',flush=True)
    saved=pathlib.Path(tempfile.mkdtemp(prefix='retail-visits-r1-',dir='/var/backups/az-baze'))
    os.chmod(saved,0o700);(saved/name).write_bytes(original);os.chmod(saved/name,0o600)
    print('BACKUP='+str(saved),flush=True)
    installed=False
    try:
        verify({name:oldhash,**protected})
        atomic_replace(path,new,st);installed=True
        verify({name:newhash,**protected})
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();verify({name:newhash,**protected})
    except BaseException:
        if installed or sha(path)==newhash:
            atomic_replace(path,original,st)
            subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
            health();verify({name:oldhash,**protected})
            print('AZ_RETAIL_VISITS_ROLLBACK=PASS',flush=True)
        raise
    print('RUNTIME_SHA256 '+name+'='+newhash,flush=True)
    print('AZ_RETAIL_VISITS_R1=PASS; ONE_RUNTIME_FILE; DECEMBER_AND_FUTURE_CONFIRMED_ADMIN_RETAIL_EXCLUDED; HISTORICAL_CLOSED_MONTHS_UNCHANGED; CASH_BILLED_PAYMENT_AND_RIGHTS_UNCHANGED; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE',flush=True)
if __name__=='__main__':main()
