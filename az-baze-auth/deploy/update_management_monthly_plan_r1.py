#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil,re
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-pmn+j84Tmf)|T+`9%~K@cU^bWKwYYiWwIxh0Vrk}lgNX%HX*O0Ylxg#>l6t&NHOfsNSM_x**5iP(tUedzfG_b=?1?73tD36iqi)6-pDA})!OCr_Sxp3M66L<DI#&F<X%{z=<-a!&vBQ&9#<Vg$x@RHRX|9i{WEm_?ycL_xTnrOCZ9kCRB;i!xdmTSl5~r%`#E71uj(8Qn!Q1K!OL#xy93I4a!pbQJxzjEhJZ$8oy6Gm>~JqS-84<gPKujJ$|%f-*AFU=fKtm_?4k;6tM<f>gv&S{lnVE*&E)j77GD+cb*8D0CU=^E6)MSy39Z@;--N0%3F=dE+k2IB|@qDAEkR7mkr9K?!48P%r1{ED3}#I>lvoky~ANTo%h&xhx{PeV!WdKYt!aNho~p%rb-G(sa7+%wNW7X*-sg<$N!1!=PL){Ge|0`ycDa)5hbA^Yo-M{<(MP_x{2A={)Tm9}nMpt-GJ*^LY#Ycb<mP+~|!)gQ1n$?IHr4QloVTul^3-8=sAo+r&I&mO>b)JM+43_we}G8f0nYEJftg_`ON7jO?nFYGi8jAu@N*eDn)fHiPlTr3=&`5_@NAT+jC|_Sc%hykj#D8{K4a=;!P3B+K~FHcM_IA6a1q{_H9!{JaT&<7aw*fYW+s#WIQfAPjxr&)|Ng8^+M7N2KPrdIT4z!~S5>8(GXXb`z-;@ZUry$%1er5>2qw?Av3Dk|+?-cfeCE6-Z<ih8NF?huplFm5KHI@10$zh5y(;c&&C3#3C|=<6co@1<1=~R5Ghrwqp*4{-F2PKOOad8Jm)AX62o?$`clGyIpmcW+=ON68H!NJYGcHgE{VXyTg-Hzdz_t6wK6X@dfffklMnDcV>&6M&U&GrAJt~y-v5=8#@JSpwK%C5>d%E!2+F@0T-b-RnL|S?^}FEeY#OP%fiUA?fPRJ&vNm{mez-StdQ6^&NqXf2gA1mfBb&j1@idj7It7afv_5=p8<<`k_(^h+7?j2#*X0Ehy{@q31UPrW}}{9g5*8Uvlh&S!>Wf!X*)0=XBQ#Edxq9>;IcXDqUMjyQ#g8a+>_(lGT}m$g;nUJOSimTzAKA+jefr)GZB<m_^Gi7?u}_=WO<Z=T>@2Z+!k>er<b7f!Ag~JmXf6aO`gu^*404`{nO6mwE@Nt2vjU!=4;c2Fa_K%f;ctus93~hiDsty9D9@800g)M<!e}I2BOq-cG)6CX;7NZo^7u%0Dd}80{$iw?$Ccb8V-)%J9Irdd^_T+?x@$9@a1ImX3*u!&gp4yaJUMScmVicp(M>1VCGcT#lcSLk6nv_`oi-R#`X%Ul^{(Z+(8MG1ZL9&Y)(#(`o}#JG{G8cL+kc85rIbduin!XWbfKDO^L-G&!C#R$e34G>f-l5)(`O-ddsN6GEL(2TK)ixA|h_#pXwg_SX_s3!GH1j0`KTs`K7pD(5?K1CyVPe3;8eH&8`-3H`jmQsk(qMTxGW@-s4ZA-_ghL`+QG6fQv+3EKy|muQ2BP3m?!$idP~k?{Gehq`I0{SHQH{O(fszH*@`ly{D!AvuEV-O;-9v2I>N*!7qylqzu0Cx!qjgWB8e6={&xK3-vsYXV(nV7tAX#J^}={AW6$qfY}BG1b*R-`oWRFtVimHoJ9bgMzhkG#vqqT4DMfQ1hZL`m-6RF**XtkwnUVMWkx>>aml}UQ2_k<0)FGnUlyPm5WQty--1gS74>ZqU1FDok%PxMi@+t#W|0v7&B90B65Rle!g=U}K+HpVjh*@;zDz-bT*okklK)=P&orNd3w;k36b00WOH%(}Y~}TosB|0TS;{|ibmig_XdZ$#1}|H?3Bg#Gk-GbBnUw)TRu?`XH4i}D$MbtKu=U*{C}4)71t3hK1q>#lVje6L90^VL^xnS$ZHN}2Bq!W2v-%0hrYrIUjJDlWgCt#`%SeRVl@+d3jCyaGJaMLD%1MSR<^;G<;tH2aK;cr#CR|mr-cV3v5Td(TvJ^4!RS@39A}j6<L`4`tQJBCG{P-A&3w#;5#uynflr6x7=)k5#6}Ba441_UVf}{p1#2Gip6+kgC6-F3~Yce(vS7=5UhHlOgu&MOkuBP?&&=xcd<*HkU_SXKE@jM=O4we4{ya6(E-`?QQ5iD*cV+L>+I8XqZ+(Z_T<FayqerI$r*aIWC$V&*EKvaXv03!+m$hCktPvD^QOaxP4JT$?=*a6Cew1C_ghc6A02D!M(N(B%|2ouH=4J75chp>w&8R#>Efh4w%?m+ZVjDRz5C}1Q)aZJYmAXxhicrbb{2@u2y#Ax8&UPyld1PktJGFv9IyXhpsVj2c*u%gKA7CIe7gB=r4nMT{Po$Y8g`Lkw;TiNehE!%c<*u(=qoBhY(2g~wmdzR(*Za7u&(ax^`BWBm((1UeEv6a2@EsKx-F+W-V8i~F3xeVQ_@0r*x|5);_a|F(JZ{o<?@v!@|Kb`<>PS%i#?|dcf-+=gL(0}(eh;m+)qH*Ra>Jpk}%?E0_iR{<TQ)}Hni3Nqp=`6Ae2cvZ))hx+CV2YL2Q3CC+0zsZn0ZI#7nGk}@_AAX5E4o1r)6Ys!YXV9NZI}$0Ff|da2L=#FV6Z|CJ8H~E=pt`Ud!rL|Js3iiV7E7Qy=Au9v6e9HI?7VbH>#QbczE2I^oIj~Fq}XHH~gh{2#`PnyC1SRwbaK7-tUZGq5=#INHoX~`_M)(M;nTo5S2p+ZjF@X+qk?kq<F0IBq)B64y4Sy-B6Qr7lB%!8K>Od{08R0K!^TO2Yl2@Q-)JdDh^lbBx|#Dx`9Anz_Pc@12D6ZS7fFG5A+NOa$7ic(RMA%2vzfOuRAez;p;iLF;@^^St}YEnpa%&#4(=SCF0Hpa}36+k$3AX!?>(tko^8GF;FtaRfK-h42<FI3M@^K1BEGTre)zs8%a*%XlHVTiZ#AOER0!{Bs=d;j*UwQm<kymA#iX(u7U0%T1=r|42Y_yKrFFbL<QM|^At2XI0Tmv3K>JhF-G@k5rr{26g8gINe134_+~HfL0J1kN>3qgWDq<WXlDp>z;Pva7iZ4LILCJ?C-+vt9rN(5ICCXbyPZRe^G7mZ5~3ocTOsJOH%DT~SNwq@l|KU;nl5vXU%C|rZ~0!nUipX`dlGr~*Em1IUwW!#DP)*piRFAA-$BSzCH2<EY1g009xV|ibGs=Xno7gBZni9)RZw<Yy;@gZ7{<3(N6sD9{nIGup@X9%RU8yE{N-E=`W^+k%2g7ndX#|0Pw3I(m{&m8F<;Y?q#f%|B^nMWJA0#Icy~O0=a0Li&ZPU=?~J;y`@i)3LFc3gisB#M^hdRpXr@;Tq8Yn+ph#6e3RO&b-2}-Jh`BQQ#@z}T8h2W^vdbnjZ6>($75EaO<Xd)We3Z7V2#R|jL3xS=8%-Z!aj(JZ8+qH49IiW;k4T{G(W@l#t<*D?y?^UM1Ora|nc3MjFTCBo=h~x}_{j7+yU+Gacr3?7_*&+d|NiIy`sGi5{--a0`tpBFTYhhT`JeRUU%vb=`2D|M{@Ikw9F&1qD-h~f1b{NWu=k4^H}uGTr3m>ogFsCQgDM&byTl3};!PT~XyC5i${}!zvnJ*jO+b$gKr#xNBQ_<AAO$<NfJk<Gk)`ETa=)D?LF#@GXjXQf8KWw#h0k$@K1Aer?}I3jg-T~J*oQe_EDTC)0hp+aXBa+bMJQb3+0J=tS+?Q5Fg_t3Cd5e)Q57*nar^iH;!*-HyfnHsPJ$dLi_g)3lm?6`4o?s}@6LOHYzt=K&Vx}RjP%lc`gG?X&(Fh8KR#?*t+U<jKU{p?J!@_6UD*F&$3^+G?$+QP0uOu}9RBR7pBmWHr%cYlaxn#VkHrzj%aMgZ-8?8jN8W9jlij^`s|El66<p@0PjP72VD*(-X5f8{sc*}6MG}KvYB{?t8*sW?#k)g^l2y!8LIf~h#Rze|d*QVR%p5E*#Y~)n0Z+^-f?NBO%&}7^Da27Lvw(UN8$Nw1yM$}(G@BwTK&L-+Xptfo^h+=+<pjRB#gNagotq1^;6wV(1)eM7NN{uLp`K>z8nD(zYu(s3;ss%9X#o_4mSUN^k{&!X#u(k@K*_j7;fvH5p_?D7>E}1Lig1@nvfq#r0`GzoPYtVy`N_5q_!a2zwO8#5P7@t$_X{a}ymGFidnW|n_a<tR9|3z!)ayB*m!5|`D6E&LH{&!4>sA07X9pXbwl<Wt7U43g8Za)_CqfQeKiDq3ZxW>0S#x}|KwOPT;CX;7{NFpcogH=wL30@F86(U^ggQdGk>C(s#RB}a92^m2K$!rr<ETx+lg#kj3K*r{QR~80PI-K>oQg6o!R5yE0U*LkjnSkCF(4hblLz+zxX5nZHD-{sKj4qr8nHGI1Z-V$gsZ+5VC)o5nw@|x3=%o*4#o!w{7r!q@>$uWlqfUIepR$8T%s1TjR)ZHE&yS0;l7?$`4J=e`STB|N4Pv=c5rCUIdMiL28$7cqr4134gppr40BxIs^{hilaZkPGoW#Ci%!xMz+D4{W1!(p4C-QDWDA-;5rG0kkDly^aYzAa1&Jd7Y6yPEc9jDPrZEIq_vrJZlEDBr0JCrz%<f?daTGX53%3G<!ATCG1!i1BL)tF3QM~d3K?lTU;1ZPqno`W?VXvqyj90yhtCO1&xj?$YMF2lA1)n~xZY##uo|&llDs?*u1{U8~+yazD^S-Sq7)=~>H7C)q59CFgXY>)#{-jhaG6dUwyuxr7W$A!e%i_MJb)lPm^_`sSvZ&<zK}V1IH1w2ea9y{MszEkKvrQduRxON^1fyvaj2SBAxi6Ti%p-|7a8Z+-kmMh@lJRwpbx7>m@<jt5gR$`tnm%g>_@Hemc{sqCXe+!b$Tbug$0`V0C#|<mvU(1r2PTD3-PO35|L>pvhuPNXBqxemLP$C*<z-X%R$Vr=OqqpXantP9tK18FMd`9r)lbXB#rG44ZH{os5}e;C-G22FD2nmUuYg6{?1(tn8Duw^h^KKOu1)7Y3W_#57(lO?>5!zg&AsgqVvW*tp!@m`jK-WmPqNdXC<P*BH+UXQrg!bV$b}2k2rY19?pz9cJnz~*aCL5y14kokA`+&(Wp0~WbWd354*(6*-asE}*n^&~n^d{0>2(cITD!VOwtt77#+yl(y^%XK^wpicwd=IN*JteR9{1ihU;_#(&O$2>l@ZuHap<Mw;eiV*1G>BRSMt!Ef}#k;fs5+ae(YtLZSrb(;6;S-9x9lSdL9Gy@LMo=;`8UT3z)$;DN${CFKXb@{@5;<Q+&hsy5G~BW_(*a^9UcM`jm!$K;Jeyt9s%dLhr>{s6ltai<J%nF`Ro9^Xm#J2*VhO9VA}Msc#NJ3|r1377+ViN`H98I}Jz+lZ$!=%8q=z3s*o4YFTH&g>yE&u)P<7OO+l`7b52XJm{%y+bh~kl)(HR^OfmDY3ONesB0N&_{VDIXjVUeh7VrU&&urcXKm8RAHBA1=m`vGB`k&^hqkq~Uk`fA<1tl@z;K=-q~eBc@KT^<jglZ2QMir6O2eSo2C|a5T_%BR^f757O+9dl28yh=aB$g+pn>~@;Bcx9nmpnI<Ms-dVQ&BcuKzf-7omZ|&u0n5EHhIWvt?0WxgLFO%`h<?8tmb*K->Gcv<>kK-wF-TRdAy`JX(K4)R)nAnQap^rU&Of0bPR}${VI^a}uMQIE>O67%=2k^7XH62TX;h-aLJ(u3mUFll6l?dO*knb=O92)#n|c$WQDBhi-YgAKr#$3<xgT@JrUN%|mGT=MS~skZjP9f22#V^0Y253-GHb*Ne-(_n60=MljuxyXKvs<OT;M3I_)*d#lFQf!@_?xLkRAxYWGI2FFz%A9BeyD?|gN|1!lSgn>0gl;BW2C4xom)>GbjADl&$1)f0V>@Cx4Pz0%3BE-Q1(@<dWF)A{*RuGlJ_cY}wqpKG!&8?a@^;Z36{hdoAK>x7$nCuzIHDEf)${_iHgSQ%muQ%V(;x?FNs+r=h1L`UGI^<w8q=$xm{e*9DHl6BQr6#qoMrz$W_GI)vFQVupFlv=ba8$73RH3d@2Zc@*4mmvM(rJUy$fN?7C7@$n`AXnn^HXrrFcm25=B)?#tU$R1uOho`Lb3Uw8+<&evRx+}Fq|TjGn5CL(jAx-%Q1KC7n}!ftgwtJY2_GVf#oI<u)9!-Nv<DYFjDn`))o+TDC-=g_pJKl)784;K$K2Vr9!bb*~+e+g}AKpp`5+Wt~VvBv7P!hqjbKL0kOdZJG7W6VGvm1&M4l12DazzI%a3keLWocC;jmW<+&SWgDRg5?k}(kKvr;fs}6ZUmQcN9pd}>|rk)z7{3-r%&YL;&Fq=WBa~j0qSXKfE&vcCM`*^WwR)r^HLZ9sT_jPD?PWvjIUyT8mL;#WgVQ(<;v1Iqvh*k={Jh-QNT2%5S_}9@TuZw;DOp1l^|BF8(M8D3l2X39fQ_waO!3Hc$Ec)n;%qjt0$`mCG%+|O9*LTzuoBtO2LRVP7SOfX@9}2?vJV6uXkGsRup4sG57(~6G7e;qAPX_7iDl5G6CouI(1n&N}jEehlltjo1og}f$Gi0xAh|Mlcie!2LE*Pe{_u>-@>Y4yCOqQX;&ZOrb4M!(FOOrw@&x9vjMn<;ZX9p1^ih>}sku#D>w8A!>mIEK_Q$*jr@LFUcO%>02CZ<co8NF@8Cl~x)OZO%?ND0|g6$1JfI{pp1YNE{8%b%_DC!lq|HM!qPf^GP|k799%-lmoulkUv^`4bIMv#KIE2DXtt3_FRK{)@4OCBkLzI4}3BoOi%+;S$W*G^*WF1q!@}lxk6RUnLOtDV8Lr*-{w5dYC|x90&g6Lat#a_tMM2a=EDRP@s6;>#3l;nVJZRKVwMEB}4p?AH6^pU|<a{;FpRG{<x!BtBD0jXZ)<qU&HjCbov8a$Lya@8dD2R+uZhIOZ97rVg`cZ?mWIaba3PCwf25$?Y8!|i{0}lFDfih5o~D~$Qqm+>%)rFD@;rFa(*thxFhSJeSYrleBNO@B6jQpb`rKRwFs|12-`Y8KRElx^CuV2>;w1$K7LmBX`9uE9Owc9)8#a^WS6pt$XK)&XS)|$*5YgrhWa#E<oo2~YU40*=J7q3r<(_B4eTxR{E4}>ID3BKtmw~_)WB(P)E^%D-A?!QS9Ft11gtBk+W%%>5ZpLHA#omlTL}?AtZNl;%Q>HBAwR9?A{+Rq!uq5)8TGs0tpM14sXSsmJNfyumf@;y>MWk_O!IgVD=a_)X7j$KR#x*Ubx=)+XrNRaq&+%A{a!oOJd70*jBDL8ig=}xG=em3<lBMY2b9I61yk1mXD~|UhJ`*}L}ifV?kPZI?_=B~0`rN>Q@HL9v=Cg>U#+BKCdQVUB-p4#8r^~#*`I!`*&(?)6$hw=XfB#ZK@Hl|i^emYZMt;MpKyRpEV%GqEZpJ%B4JF~EZoq6Th43SKtU#Cv;C*<VUNF#7wUzzg$w2ku+taU9%YP1a(A6cH2!F2%O9hFimhzLPh_T6xT(^(!NnF4m=xty=}2&_K?N)*B0Tu2X<W&Y^Cxb#vZyEl6xLoH0J1z=?P}<?M!Ef)c5SU`fP-&3589GqHML0Zg9D;^&3x;_Q5skI?<!>BS?Rs&b>E;bZpwl>aTOpYYqfM*P}lj@c-i^2#|u;SULUztWm|58#aiX%R2Ke&48IYPsPZh$C{bj~V#c|S=@O!Cs*=X&hU**yWXEkT@-wi&kZRwS@aFI(06xS5xxo;;kY!4d<ziW~XG5!TTzFqNl{+KX!ai~vtiu$m@#hCYTb_gi!-EJnniW)XEh`^sqpM>i+2ti|lA<jR(_nUep3>4ER&^)wR2A)<!mWIR^G};n<STU#FyQY;+E7LfugXQjp-G|IzMh;MpVAZAW?3XyuTHI0BY1|@r4Ibk9s|7KEp-mH^M4abHA*>A=cyct8^%<YZmD~4ktY3a=NMRnYCJt03T{cl?T|O%LBNaAa5&-T=1!KEJHf~8Y49=HMk*suaV=AvmLGUKLpJ?jx9Nc_ul39=B)1zb7rC(DwG*WRVjw>dvpDAcg$`z(ai53a@=<4=EX9>7CFQW2c1d6cJKT^cz{iiL3TSY&3DGl8dMCrtd%t@;9Q44Istck8XgVN@@CaMlW`L9sWf-SbajdWE&OFtevZZF{SCkn4@FfIpJ2yeG12d;cwS%Ohn%TNU``WpoutWg?wp$46@v^^bs@fw7x^^j)5hyxV)iVb4zxvuG{N;GuwD~&?+6~tLX2Olqn;3lkv+E1*Mint86<ShN*UhwXUU-id?mzn3xYr%^CjQU8_xL$Wom*ztQR-iTIe)(Q_@~3SgWkyRfop$^MQf;)P$>Z$QXTMZ8WsNul+PkhB5)39jm3N%k3MKdWNZXQ({+1$tES5>mXCi4_#;vKo#U|@Mok465BWX7(c4%(g(VAB-~+6Ldc);14y%PzU?C1#!FdG;<|__qlZ6`#A2&DH?adI@zo@*q(=1;mv=fjj5ctdhsbvpesu)r#37BrGa?^I3K$}=-v0{PyUV_<`TA+x9+V<u0u9!S$tt|`3$=|!os>Y<urQ?I|R}0N0p&(59>nqP;nE1rRD$F)aEJ0w?w{32%v)=Ar1&t~6bcQ4KXg8kXBpJCV?6{BBo&kRsZN)OLQy}oDQBBM*>bm&TQRmf3hl;&@s)O)YOI3L+z@D}ed7mENErV}JPitBVXf+jCvZNK)hq_96LF-Ju8VTCsX#i^Y8R&iCJbQM1ix+ldM{zg7oza;pU6S^BU*>rUZK0Mj;zHjlEE?O1v6_X?%D}Q1T#pi1>`nExv}ua=6gvhN>tISE<*F9k^^{T+p}`}i4uU!tIgMS8WMzA~+*w!Aaivz8hkItiRDwiv#i;&%wmRo4bXsZs{S&)V)I3`&bN<#0NuFy8lGmJG*+#R0Klet1-mzb81d;rm7M?odq}m}MKUOE7XglI$u7gcKTAa?C!#*na71+)v6IZ%~*-i_G1d?mE;eiRdwBI`fQ>FG*>5pjEeYLX`X{x`*O*B5Rx~6R4HSK7@4QbE<XWLhVgLlgE4^Q8l4|b#OTH9s9&-HC56)pCa6Vlj}!gbtEvwHp%H2aaM(}+kk`n|6=^G-YC@xJkPIQn_~x(Al=-N~^p(ZoUQ8^clmRe#Vq_Q6Z*zF~^)gEQ>o#&Z8H_;0<j+4PoJ$~0TVoag#;6uQ!~QAmX$ck6u~LWs~kX6Kn!uS=58dj%*+P=xR00=TP-uRO1&$`11WD`i+fee$-Zs#x)Nb(T?`P2f__LFF=~&gk{t^~acW6gkXl#8Co-Hl!Kg>k74$&(_h8G++el(c@5X<vYNV&LTp47-~B-6(}^<*c4p<Os(zXLM|@s<Ib5|tnQ{f2d}w?U_tJ4gf+cq>qd@9b0?-eLkIWMs!$Dh76;+U&5w#dvT5W~h6^;jS#8txndWA@rKxV^`4Ak;`(4pd1%iq!y;k<qPd_=&9B>)@dAMmW2{ksJ8uf-v@(vr1kt0@AB>Kr2dc#4<oys2g$C+nIlHL09001FR4O!VI$UFNi+z~Oz$|J1#ATQm4yUrm97A9}*>5<y6)ZAw%q7BD6=+rw~C*DPML`Fm5QmBBKP_cmEXhH54B=&R6s*Hem%%Ta#<xSoRVw+BFcJPnAzDcE;@6~x~Qm+!)E>(p9>*b(e1+hCaZY?#^iNkaXF~Sb-WWxz8gX_rXy>qL5$`sTir?j;g{^-!yGDN+zTh$QAt?pT&SFOr@XBtP(XK5)nr_3a-bPR$D5LY7~)o5GR^aQM@?RrC)Py4_<0_@Ut&FXmfZ)J0SgOX1Ny71v8jqOkblXkW?*(2w{(3Gxismfilpq}Z{_H}}rV~CE6Z2aSS4bt!ymdKqilVm}=)e7^hwf%=+dw%ih`QC%+RNvD=^tv?S4(Ro#B)S{KfsmBv?%-C?T!zJ`csL6sVbwNJj*^JVtNw_R_|1GQv8wld4~9oW?SP^ULcb>S8!%rNW?7rz6N(p}{*uG)Mgym1Z|!adyFLy{bKF>4bEb=-zxiF`t06wFjW<d;GByh!v%Uq|Gs{=FH_Ks~StgEguXpd=26ZeMH4{{<OPkou9dws=FgL$54|jNDGjwflR>g9YwSr{sn2&KhpG(0^?`)u%{Wp+=4J?x7o<+3zFAd_@pS9cZ>y4WQ8`Q4idosqAo{{;PS{HfxOs)IT{gcz-2rC}Olg{yR?+_0iGMk4n&;bpNM-(Ot@a&7I`TV0_aTA{4BIsPcB9lmAMi5v_T-TsUnjLvcigT$oyp4+MkJ0kdt@b#JI?Xsa?Ww0Syv%b?o+JU6-<OThY0OSBC-TfUgWkK-UU$;Ng~7pLpR&-0{kkS2&t)CN8H7i})6OeSQ+Io(=-iGQ0hoe~A8Fwq$-Yi6T&;A>lm2+zAH34$<JFta=&)XzWMIVWNPhS5B^_;rWfmJkYRAO0EnfNHVoxyR^;pEyoPG><z*oiaCIOXzC-V^c%Ode1F2hV;LC1#)3lEo|OqMTIh>T+JyCQRc?!6z|GK}G1!$;K2Hqyt@vQ3ych4^OtelU66oAkSkv5bOhhltcCfd7`mq+%nT(+MKw6Z@0*DqPHNJ(b{g;l@%qZg*MEkX14+kXJ$EG7i0!%*Xi?AYN}YG5UkakPg}r78W@s4k`)i+fnYfe-#KY*uoFOMVvakYt+Hw2A_QvU$u1Dn+g4(be4H2FKy$O&heYx*gA0VpItho53X=M&st3=Zpsn;y}f0w<rtl{?We|<e}#*G{_-z|1-F0t@~>b1_n-e8c#Gy?f82SAY@$sMkPZK}Z5KqlEVA1;+>|0(K&Z1qth}=4!a~CNap(vRg!Pf)=*}!4y>o4I=9%)&pb4Uog<uTAiibfUyKO7ByQq_rYg499aWIZX!xNc%0M@4Cpx(ajje4Av!NZGSM2UY{1i)$L`4j!r2Tg&jX2bMRHepl)1(gKCkIO&WSa*TQG*Y{nW}9V;MSU6*+Fvr!xJ)O$g2(xjLm23!$HUafEe9!a@eT}7bA}|naoqp8XEb!ve>9Q7biDpH^9xgVI_e$u-)-qLjf1>c@3*E2|FbIZCqvLB$M5~q<IaH9T+^;$0Vgi-<q?*MqGW>G-)O=0EtGozuw=@(;$?#}mTz32_TBrwT|2OzhdJ^cvkA@xHK^3{s7FS4JbW|iR+StSB~%Mpdl&nd1M<wPvdl$$XFb&qjtV*~sHia&;PbuW8Cs>}N3JxxKAp51(0o`3+y@2kQR)%LD%zM%<Y@zowp3z`+=tc+Jw?yl3G%oq1j0;}>C8Otr)gn@H*?izPP4alLyQO9V4S`bJ}wM;-d?MPMNxy!tKJE&2)*h})M1j%rW-?8p`FQ*$5wR;2jXMXai-`2>f*&)`5H3L>%5A(>R>mNZZPZCCPFkv+1{8hReV#|ZuyN$O@&l+m($@|p2AFJHE*I2E1tYh*X^6ex*Y3A^_^Otqq9OA>u)B0zHO@9`Ul?h%O8=KLhoC<8=QxRh)M1R=Yf#&@iVhsA&4izfw^Yapn8hVL5d}Ys`+wJzmx^`7Wx<;un@7pv+Y3rM#2|h+Q65($^asw?CrK%KjI<Db<<rR%T?MGJj0+r;2OQq4o8ItJI{9?R$MFDOr4|ZnE$ym02fRS5)VomcYf)ud1UYzm1Z?s_XnWm`t`v?c({w)hZH!|hT;w&#F~MdW$#a?d^y!sUf||gZkaPt%uR=K1<-E&nQFJWCU^DAueMqjN&t?k7!?{o;7i9Gg2Oga8tkawJ3buy-PfJLtL9NFVLYFEXV<k>4+65x!P)i24*(B-F6!2g@fdf;y&$JaYKFi#%<e$|C}Cd_24Q9!FY&-Zd6bda#(Cw3v_;Ct@-1I`4}+9D6hVS{q}o0Dx+Q$K=?i|-EpVGb6rKk6NLZo6c&x?424dHEHVDjCQxVu7j-=SZ`=e2B{JPg*wi`OG%a@hfs$zRn<fDqYIVG`~FJL4}F*xQ1(XTcnm>b6P*x->BWao}K>P<TRV+|a}LOL{%GMummBQ;QG#rx^uF*VoP1x@!Ij3&hxd5kLH+On6k$B1)rR_VzL+P4n@k-tm236xC5ZB!qHui!bpHY&7QyXNDgA*JT?&Uy(%23e9K&;s%FwVF5;WZ|YFW^>>vc_3)WFCW%<1*>{2{IiKm%<ru*rlBAdu6h3JcN2Usz^a0M<pT|IX2k70h(o};YUh|V@mRuyVkKE|g$Ls~yJen<e(G`m)$56=(TSIhJn}KVO1%c_s5)@|+A%xFxCDr+e1idHAsTuV{8W#aW6j|>z+l3|2GcAkLUY}-`Ae`tI9Px;e*JRT866@vlToKT(UHMJgS~o(ipsXEJGwUI_k8k{bPtUzqRP$qsub4RlslV))TewlB$*HB^)^VZEyTfIDK&!78eShsaEH;Hb9<@GeB<AXRd0-`f+95+yhWtW{T#g+aDcf%B@u4kT%5Ho_UCShvKhd@eaxCvN0nAf{eo?K9WCH3L<_6A&1hz!ZG%w4!l9hdMmlSnh4<ds{KCQQbAEi8W_%thNPkVmO<@MDJljqxHZR(z;%tQ`ayOkP<0E&O-WEYlSs>)HYN{Yako_SC`azPI7Y$|uRaAJ@aQWWnOr76|rYM9dybav2)`Pu2yV}@rGyF~FNbMH%{mUeq;tI2mUf=4xREsWkdkivsA2gSbdn#`NJT6f-niXGv&)9tf#?{96jtLh3@E9C{?(uN^X4Km#k698@9VPs7UwjpW-YWji3NDT|MIfk>;(RjW3Qttuc-naPSKxWtICSbi(upTGeIOUMtE??m$h)YVn+inL!+;vrny^zZ2fTVD>-wRwbZ#lD>V4&uOASn~?EMw*iJxv(8-KY%_PjL(yY4j887Z1w=5ACMwF2Lfps`cX7epqmrO?msmdBH>j9_(AB@eAlXvI_ekI$kcetmAt1|LG&&nn{#+UaHI5WKI$o<4MadNxkP{=XYxzSkoD<&*p^`$=by$Cp>7pv9?ArqWms;CG^?dswrAl=kCq9^plz+4np0=xbmim;K&f`n|V*I}Rk|@l?2G8Zk>B%UU(Y1?}9;bFi9f(Gx;M+2^f2=XvY7^J8ll{(Wxa9_r!X{mJmnSVdM;_%mJ&>s7Wzrx?ZmOs*A~t*fM(;n8a#@mpCbWp1GaY?=Fp2B)g|;=(9k6Mr;(JEptS(eUsMyB`~irQ|~BOBi^yD5jq|JumRTvE`k8qQW(^P3g+Ht4<oV$tiNGeMn||E}!6jOuWP2G<)EEPjn);+Dw28S_Os|<<vqIQoR6==4|`#+A5@fEXv}=CwY1^CXP_=Lo8oqalv!J)m@(s2R7U2_E><iPcOl0sRTWKQ&?+$VC3kP^!CQp+s^i{t?fVf=jYqO_Q#7Y(_u(<{U6W)+7JnW7WDg|)k8;jacS*6$Biiu{~rJj(?b')).decode())
ROOT=pathlib.Path('/opt/az-baze-auth')
SERVICE='az-baze-auth.service'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def status():return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0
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
def audit(mode,candidate):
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
        
        if mode=='PREFLIGHT':
            for name in ('report_storage.py','index.html'):write(d/name,candidate[name])
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_MONTHLY_PLAN_SHADOW_BEGIN='+mode+'; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d),mode],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_MONTHLY_PLAN_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_MONTHLY_PLAN_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_MONTHLY_PLAN_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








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



SITE=pathlib.Path('/var/www/az-baze.ru/reports')
def path_for(name):return (ROOT if name.endswith('.py') else SITE)/name
def file_bytes(p):
    need(p.is_file() and p.resolve()==p and not p.is_symlink(),'FILE_PATH_INVALID '+p.name)
    return p.read_bytes()
def digest(b):return hashlib.sha256(b).hexdigest()
def verify_paths(expected):
    for p,h in expected.items():
        if h is None:need(not os.path.lexists(p),'UNEXPECTED_FILE '+p.name)
        else:need(digest(file_bytes(p))==h,'RUNTIME_HASH_CHANGED '+p.name)
BASE={
    'report_storage.py':'91af9a91334d3cceeda95f809ffd3e3e1f0e2a82f8834ae8a1fff858ef9390c4',
    'index.html':'5080a726fcd4fb25e54da3ee0933c646f2aab3128342854b532ae95398685d18',
    'period-view.js':'ccbe2d7cd8b824c3cc0ab7ad382d2087819c3ea2f4e06af6a7d855cffe53d1ec',
    'retail_report.py':'27b9d3275f85c7a4c9828845a670f257aa7e4477244e2e5fbce86c6b46b72d48',
    'management-retail-paid.js':'616173b8c587b3ad975349d6a45b66e51e9191a2f1307b4a96fe169f5f030d6b',
    'ident_retail.py':'5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2',
}
def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    names=('report_storage.py','index.html','period-view.js')
    addition='management-monthly-plan.js'
    paths={n:path_for(n) for n in (*names,addition)}
    original={n:file_bytes(paths[n]) for n in names}
    stats={n:paths[n].stat() for n in names}
    protect_names=('retail_report.py','management-retail-paid.js','ident_retail.py','ident_az_reports.py','ident_az_v2.py','ident_ztl.py','az_readonly_access.py','completed_visit_totals.py','cash_payments.py','server.py','app.py','management-ident-daily.js','doctor-balance.js')
    protected={path_for(n):digest(file_bytes(path_for(n))) for n in protect_names}
    for n in protect_names:
        if n in BASE:need(protected[path_for(n)]==BASE[n],'PROTECTED_RETAIL_SOURCE_CHANGED '+n)
    if os.path.lexists(paths[addition]):
        need(file_bytes(paths[addition])==PAYLOAD[addition].encode(),'UNKNOWN_EXISTING_PLAN_MODULE')
        need(b'managementMonthlyPlans=monthly_plans,' in original['report_storage.py'] and b'azManagementMonthlyPlan?.configure(payload.managementMonthlyPlans)' in original['report_storage.py'] and b'management-monthly-plan.js?v=20270102-r1' in original['index.html'] and b'azManagementMonthlyPlan?.dateValue(' in original['period-view.js'],'INCOMPLETE_PRIOR_INSTALL')
        audit('INSTALLED',{})
        print('AZ_MONTHLY_PLAN_R1=ALREADY_INSTALLED; REAUDIT_PASS; NO_RESTART',flush=True)
        return
    initial={**protected,**{paths[n]:BASE[n] for n in names},paths[addition]:None}
    verify_paths(initial)
    ns={};exec(compile(PAYLOAD['patch_runtime.py'],'patch_runtime.py','exec'),ns)
    candidate={n:ns[f](original[n].decode()).encode() for n,f in zip(names,('report','index','period'))}
    candidate[addition]=PAYLOAD[addition].encode()
    for n in names:print('BASE_SHA256 '+n+'='+initial[paths[n]],flush=True)
    compile(candidate['report_storage.py'],'report_storage.py','exec')
    if shutil.which('node'):
        js=[candidate['period-view.js'],candidate[addition]]
        js.extend(m.encode() for m in re.findall(r'<script>(.*?)</script>',candidate['index.html'].decode(),re.S))
        for source in js:subprocess.run(['node','--check','-'],input=source,check=True,timeout=30)
        print('JAVASCRIPT_SYNTAX=PASS',flush=True)
    else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
    audit('PREFLIGHT',candidate)
    verify_paths(initial);health()
    print('AZ_MONTHLY_PLAN_PREFLIGHT=PASS; SAVED_PLAN; FACT_AND_RETAIL_VALUES_IDENTICAL; DASHBOARD_UNCHANGED; NO_PRODUCTION_WRITES',flush=True)
    backup=pathlib.Path(tempfile.mkdtemp(prefix='monthly-plan-r1-',dir='/var/backups/az-baze'))
    os.chmod(backup,0o700)
    for n in names:
        (backup/n).write_bytes(original[n]);os.chmod(backup/n,0o600)
    print('BACKUP='+str(backup),flush=True)
    committed=[]
    final={**protected,**{paths[n]:digest(b) for n,b in candidate.items()}}
    try:
        verify_paths(initial)
        for n in (addition,'period-view.js','index.html','report_storage.py'):
            verify_paths({paths[n]:initial[paths[n]]})
            st=stats[n] if n in stats else stats['index.html']
            committed.append(n)
            atomic_replace(paths[n],candidate[n],st)
        verify_paths(final)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();verify_paths(final)
        audit('INSTALLED',{})
        verify_paths(final);health()
    except BaseException:
        for n in reversed(committed):
            p=paths[n]
            if n in original:
                if p.is_file() and sha(p)==digest(candidate[n]):atomic_replace(p,original[n],stats[n])
                elif p.is_file() and sha(p)==digest(original[n]):pass
                else:raise RuntimeError('ROLLBACK_UNKNOWN_FILE '+n)
            elif os.path.lexists(p):
                need(p.is_file() and not p.is_symlink() and sha(p)==digest(candidate[n]),'ROLLBACK_UNKNOWN_FILE '+n)
                p.unlink()
        verify_paths(initial)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();print('AZ_MONTHLY_PLAN_ROLLBACK=PASS',flush=True);raise
    for n in candidate:print('RUNTIME_SHA256 '+n+'='+final[paths[n]],flush=True)
    print('AZ_MONTHLY_PLAN_R1=PASS; INDEPENDENT_PLAN; EXISTING_DUE_FORMULA; NO_VIRTUAL_FACT_ROWS; RETAIL_FINANCIAL_ALGORITHMS_RIGHTS_DATA_UNCHANGED; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
if __name__=='__main__':main()
