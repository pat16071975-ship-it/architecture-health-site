#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-qxmdw1Koa{nr9_Ov8pnwFjHW>+qItH?^C#+G~~Ighn{cqoywxuQs3lJaAd^t1Oj1As5d$+kWHqw%f?g1`V6%o{^~d6s*zKTjU)^zm6&dv?Wt!#FRzDAGJ_6=ZP`?FaEP$rgdHWr64KCvo(sEyF0tAM+wuYkOLp?8iZIpJb~86oZFgq2bwrV9dQN3xmwQiYLK8HenXz+G!YX9<(T&=fPr;tW#SXC0d$=cU}=_v9}KL)LR6WCcyhzk$G_*263Tn;;^u^B-7T(2Dfn#_<?VWNngd`I!&@dTNIBeM)7j3Z^;{bQ-qPF1z8p+=$~6!8hHiQwB}K+;zi`;xz@{W`s>u_+tVW3EQ(DQnBA*b!#{T!29ck;&ZVJy*^O@X?S;Du<HEEIJxRsAy!E|evv$3z%`Y#j>UpF3`YJx_P2Uer+`-?SS66ZG^mP2u={&qzE|(qryNdl_sSPHR(b$O1ZWdrpvDSIOqo3)y_En2Tn^0_-p(YIME}XvIKRG=$MoAo4n>=uN{mv}g1ZLSvHPUPQktg<%{$vkZHp6<u!Ui@N#m=Q#*Nda;<E>`ccWUNPqq`*Z-E<qCBpDZNljtsRi4<D!7q?#KrcL-eyVb|ToVEwcHc{YuzVCuQy~oxtVun_=BDKF|6$<C$;b=CP7=mid=A>HSe>j~e@%){WXoBTtKVDl91zsNf1$e5Z0!gGI;Dt-3Av?_$MP$7A)jG5~^k@E))9Gejm<QT;I>@pl1Haq^g&-BfwDi%~9SuIZ=ab=wsV>Q8Q9L+pnlPB!&2qRnA>MtEz$akva2<#d^y#4AAD^AO!_jc2V8%{I6o~$TYJ)c3TC7uEg%wawhi7FEdj0-jYGpzK`OX_J%1hp6SdeK6sEF99tlO-eAJG|)X$SEl@dLv&tIo8Z&H7(EwJ~J1n#9g^UX0$4#ve!S^z*b2^tk#S4PZ8b2r*FAfy5k1h0hO70~j!AAY8RDXS5PRv;b??stsmH&eJq&U@t5odKi_ag#}rM1R2i-w2p;hbJbZzAG^13a&bD4>)O*%$cxO#>ZptNoI`O}WRErc{lsd*D{iT)w)P&id7vd}5JN9Plxz1{ScLHnWInW15hgKf3P|#J!MAoD)Yv`m&E9EHen3#R#?Du&jbP@uUwdJ!r9rk1i-Ocl*_}p{)BptBK=^6~sevHYtwW&^g4io`>&P@)1VCMvktg~jxjlA2PR66t&lZ;_Cm$!G)SnD`Gf|vPE=GM(?46$vMkj5UOaq{QH6^LWFf*&vE*1^SKW4=Ss)ysK8JjIqE5J=)Zm+;5L2c@o&Dr^z;psq!B-kQtwC?_JB4|Ya*GHOz_g0Rs%UK+W9aLKvXv?ys3ctLpDyfXo5^k`GqcC2{3t(gcQ;WEi_cX?O<%gO0rTR79abMXpe_ZpeyrO2kiW6V_;%;%f#@(`hL9Hra4Y$dCO!st&>UZ23*B3{!0)<EwHpDXGH`kWpiVj?esgwuB1MP<vm8E4_0?{USfqY)SS=Mia^|Yy9j<htqOA0qjATDSd+#(CWW$5FIcFUZqaaknsGQ2@S)u-WNC1AR_pcSl-0pS*$w25=5Z3rOPg?H*gE5WV@>cYk%K*zzN(B>idG74e-#hSNR1Zg2JFJ<f0!*1n4>=y}N*7=RNQXvEUs(@>lxSI^3fu^@ft6P|qK~~*n!3_<WX(=quMF5jDSp<3R-mP7dEx{dd<S%^}46*cOnFe+9@Fs=?S%p|aA%1W8GEbK<p&y|^i9uZyS^PuU%JQ7Cbnm4}EG|nj<-!6u_aTj8W!G+eDC;6ncmLQVg-4K8!NsJO9>jgPd}IY%-L1V0I~1%jVP-85SRQ0cZxhi<c)RD1?k%JtX@G)_aJNXR8t|r_rxBF4*%X7!U65tW!rf8}mm)?zH*~Rax~0oaMoCZt3W{A(R1Auu<V}=HUT+8}RtUkvBHH93=*si&!aT_yHJVDU0i)PJA9j35$OT;nwl*a~^koaEkUFqAV@2o^QU<v;-+)uS7=FebQ3WstRiXJ|zG7tqzoMpuv2=Y&fORGJ4r@~Hh;%_iQMS!G(zoW1l;`QVccSbc&<1$svAe^bV_2e<^ci3-2uA@pxeE-S<EAu#e$sm6>_N$`(*lkYSk=4n$fMAJt~LC;oEDuXxi<&lkqXYW17IH90>05sUTb;mrTJ}AD1bmAHcV_ZP%8EwZkNEMSKk?OB&mJy0M;Wm0%hK@!^nsdKAivnXYC)L!Qh2NfEPya(O}+QOM3x~g}VyPhAzlmw<2#n_q{H(C{epXMhD~IK*v<(!M<!~S~Z>gwWf(X$uFIbX<BvIOarb^`%lC7HpT7!B1s=@f3Dz@o^JtTVz0yDitUL~E3?&Cuur|SsM+pK$lmHMUH7uTK(;L|hP>;&f$=?<S@L!|?!R}ZGvMZIYck=3tC;-<5HCi<Pv3(m_f-iRYZ;R);cc$jKut4I*tN^p*tSo?oZaMj5g3_8-a4Ub5hY-ltkpV*(EirT+49LCw5XL17hJY)HCLo)dnvYG2*Fwt2r1HG(qW>|M6m4`z>gqjg$;I+m<`uO-kc96XR16J!%Hx`yN2G=yTY)RFwM%#Qq6aYnc;MN+M5l>BX=~O!Gjxr7@PnSB(VKQ62^w=tl<5meF!or7;rTBN7&Gsw<H}(l8}Uh53@${@_ks`YLY$LGzq~E?jX!8yA3h9v<avI$v7A7^&iX}1a#uQ>A^-VC8a-iq~NfnOfq(Jr|sor3mE2}{x_)Ez{wKbLPb3SLe%EZZPHzvA|TOxI_S@|L-bz4jJbt_WwazTnwM1b%+j7cMEQdYbqr<Ih`aSReppmKNc#8?X~dcNZ9sO?0?Kf43r*vtz%WP6YEd|rMv~Hmw==sX!5ZGsEVM-sMF*eGPPH32OqukL2sliT74V)1>p8|Hhp4OtvhvM3$XF*_#gOPQ2yWmCX=9pWNaoWz@Ix{vs(JDt39MJxX0IQ?tiv&fr-(KZIFB0X8J;=j*oxhSiS=ig(lZs4`>5bf#qy0Xu_aWqo1(?l6A>^8Q6bVUCuj?6j@eL@L<fZ`cL5z5Z&F7*w96TM6!-FRs}nbN<mBz&!}JYZxwaOikZy{RZ<fpO0WMD&)Z1F8S#^^m8hH>c%_e))L>fJ{lTBf@L783kXj^!Z8{ciOTnto=&#T}{i&n>?*vl4l6|okwJu)(t%OFx&6+z=iT=n$KOQ72`-;$Cn9jmT#8Wx0|xl=HFI-P!Ur~OH9)_>>rCjEEA4+D49I~zby{QY7$siZ_RyrMDAgqa6Hs>V@MrI6R17j1yd*6JH~Ei^RlYQxGQo5Zvm;nsKHONf$gg-PQQw<VdEJ-P(SQ6$)C`UHtP4N~7p+m590x^ejg2g(thk|RG#Ib)c|_clBj81a{S?@+&X4v${cs$Nr-?(`0yAL*!;>*Dzu`qifM^6-d$U-IvZfXkh#{Ngv=lyF7s<yH&P^XFQ<$G;t2GJ#ikP9=DF!nuc~(gX82tJXx8ysHGLcq~AWgatCP#zJi-A&1t>k~eFtSv{3Y7cDOT+KR861N=`HE(w#=pHN-!<e|~GwU!dUF!p=DYp;9156Fh`YEd;A6xx>uPUIDA=F-K6BDlz*F@gtjWFNKSHmCv2lT8M9oR&X_s~59B0?b;%qVUKl+!yLpBUR2?26`Qi2>_pvDuOwq!G%QIM{T_+Sp8{tVQ{Yr7dNvsFi_0FP4omK{wdm!#gn&BnEuE)xCnnHqhqQ76iLpFv@!Td$$|lNbHm|C4kpaK#p)_vX33iUC-`iNJ<f3}pI}h|hkxWFbq^T${gXqt-0-$oM|SFEIfXAo+jq0G({rwoZ8lj%o*}nVjZjB+988*sy?H8#;I+l=+<)Xzxk|ZFSFv1)4IhvkKttX4C&SsW-#Z0`vo+<=QYiRG2M>3bhu3&88INb8UO!0E;=ucJfA0Mm>=Twr@CvB`OX3d^I7sGyK&?}SG-MrpkI-%Vn{}EScx(kQO0vN9@<kYmNIqPMj3X+!Fx0GNw8?Lk(MChac!U9q#<$k_O(~+}u>-1iX%A{C7sug#M?V{!jVGVo{^@u$0FP9zM;;X94CfBdmK}P+L|*t|T$-V-lJJgdPI|=9d%qLMxF@e+2Or#d*#UM=q3VE8#nx%%46Up?Vy_Yi$Znk*Pb=6J>qq9G6{h56MNX_^lp|x@-tTU$h~MGKU^H{#Epopav^$|~;X4KKU6>{D<?7nGQ|3ZcPD@%yRkPYUubn4d<R`mL2k^yb?)$-K>Mpp>E|OIcySKrE@#5&|uH%oR!NeV$!7U&)KvIc>63CD(?t7TT{|@1^PNCPr7(z4j^{3}CoWXhkVG}6cuKW9YwOw|$dAcX&Pe>j1PN!-a6&A1_KLGK8qW8(@utCrY8$?PZH!wL;BSwd|z@RzQT)Pqw_AB%`oMDH#OJM|<fIA^<_b5HP^CaCw9CN=7%F}r%Wlvsf^8kbxC?SFEJ_aY%<2q;)<_eey`xJ$@xP?H6V^G|NxeBn_BL0-7LTXDF4KQ-}5oKc*=6seYp0`~(iKuMh{O^4{ER$+<vUj@JScV`}-##4cEz&zYDxnDs{mX(@>Tuj!Q4)9uilv;L7^6Kh=5Ld(fDta*o5xhuu-nCh$^$*0^xmHJ*sXH&0=wb}DW!;qX3s%8=gZS^DSE<kx+bN7t9hP8G>B<_tNejAg&KTUt%P*(+=Cc?4!NIO&!4aEsbDtF?)nj(L9!)41SR$Jv6kR2(|FoB#b4=ZnAH#E^2Wg(Ikh4y1>{3In<ADVAF@L^Jjthb7R2Ks0&~YVTI`WY#qq^BC#tH!W1$X4UFIpTU9O~ckSk-@B_3N|iCFHXj;#bo3tOrFe9_+X7M@zI|N6$Z+=s=ML-C^>k~G(3B&WH(vQ13~z8_3RgHyK*xk&nsGe;#8mA<&_ta6NMv1jo_s(#Wqy^E6}3HKIk>x)k3(z)J^Gm9Bgct@zvAxnqw->fo%S+C+<chwmV;k5pk!c{Ivy(Vn%m}5s2`b7)cZC4=<&y?mLpMTcBnGFx87S9p&^#D(ai(_SkG{Qf^W3rll>NzC)8@-MrM$zOKx8BS-?@g!2+Q;$a{q)@cn(@=wsVk>Ri#XQCli}OpsCVkZO6y+;j2^=ncIgP${RsPQFx8vZlHjtME)tYyyGvra!Z3+Rb4|v@zmDC(r~auhp6_q*Q!sx%DnMRDEc_@A3n1xh>?<?FB(3I}h;%B&0`VyVhyYk>5q09AvH)yt67ckRSSd3GgHOXL%>5uwv8#db5|WK@MA5sPS}d~I>d6CQg4OD2DU?J3A7c||0qH}(b{3*Qk-Da)F#Qt^F3d(AV}x{y2+t41>5GFEaRA~&gFL1LYyK#-8yh0cGY^@qMkiOw83WDIA{=?lpy(r+2Owk^u8{D0c_8Kroa^0AO>`^Ehv686M@|aJEmmHg<khQJ)^iIcgS+&1MQymT_Agp>G{V+lqnaq9B_hdAPRJVe3Nff0L0qh55=F_qE05Z9nV-{&$cq@dL9vHXQoO->eYVmq-1SbtSPM|XBUh=&U^Akh2Rjlc>e##7M&5OqjM5Oe>?+Vq2HZ?|3o<Ux<Y(yvMXXF?25+!MHWG_3Q@1L$LqFzrIH=t3_C7VSS2ArM$O|cnDTRQ|ncRtRE3T179EIkY5DrAlm^QHRR)IG7WS1v`?9>ybbZb8Rn-gtM%d0a~b)Y8?l@mJnrwB2#qm1y@D0;bw3mFDl$hmUDfpQSro{ws@Pa!Taq$lLGS%qF*K5=yzu+8O))amYjO6KATaXzO`i8P@`;E`eS8B&uxQn47`(yicSYO@A)bej)~8E#50Iu<7{j?+Mm2>Jx}auY>sjtgh{WoQ34Z-06H<;BrA-75R@nbS5m(plqnEwk<pcHl|M3^zJ-Nu^tSPH9j%nNRA#MR-Y!<+eSdIDR)B%UM+?tfTRpaV-^a2h(ry{EnG#Gc!*(zHxbq*G~PRaJw4~td6;NxEt*DIwa2N2&<w@n_PeWFRibF__Q?M$>l`Yf&m5T8<3t!+M?bh#Wo9`IHgn7!KWSKSQ08`NVDMMV*P;3r2~pPA1wU?afFDW&E29{9%m{@`horw#fuCOLG;!RoSFXzoUnsLlGHI6H~-l{j`_8AJAJn^EZ@L(>EE+5F6E4j&s4I=sqfUb9X&idA5UiPa5SCuPEQ9Xl-{Q|(;he#qEW?eat_Nr3!3$Rx+OJHu2jw$@L3`!MG--eR=%o0GdEi@AIZ9@HM|e9)t|xU#x742^D4|ZJ0GZ8>0YL(BXc%T{A<yOI*x@=%p{a0w#&y9u4|T5um#7``@PZ0@T4~z@HsUl#Z<>Qn1d}+)Gpybjn8{;sU2*R!8w_~(}s(tMyF0S2a%;i9i!PHTx9)hIGqkhZ)-dD_M$f_M{X>IHpo7C&1t4)xrm0-ZRwO}^45hBKBJh}Q$A6XK*%A2HA@aq1ffA$ay<P_7P;`;C>EG;DsOI3q6f#iTq$IvpF{nC>i2`sQ&T!R!X0sGYI>LOW7XnO6k3G`H2pl9y&KGieKBL{CsigB3s`{vkx8Yzr#de%M2<KPXP=crncO=n1a9NTP*HGuQ!I#>63WN&%AB-K=sT_0$kj6-Z!no@!_jQaNpHD9dA*TEVuZ)Gl!5NvdO1{j?t1<@j4g2zW34xN;R>t9RV^)H@A$4)Sew+BMN|9GJG~f8jlWs+cgPv@D4AE!ETbKA+!aOo)!fs!qL9{q`{+jFOTB~mJ<^O?v!H7A;#Y3FgiWfS45z)<L~6Ay2I}d5)3hN#iY&Pg{at~mH5{rI!qd`f$PGfi8~Ro*-0eEH2t$_!w$ECbBEHShZOEIz7mPF=^f|eMNOoV5?sXOV+}d`Pm7%?vjL&3*1MI=+ogd!~CIb=rp=3m?C~|Ky57eq(J*#JN)WlRf=2l;26GpjE2rLK?I%KM?^$<wrm72|9-XdAAtL#eB@@xngbg1#2d0ag^!9r&PvCJB}<s#)=oWE(1n3_brb~=1N&>HgXpLHVA`n>*c_7_`sJ{i0je%h<=G%fOad)x{qwN!{CCbkI-l5lmzfLq}Gersl@Qs()BMxfR<1$&^SKmxl?OvEcCbf|7XxVS7ETo*PAwBe3iGJu91zY1etnDM&G9?lQ+azy&+-Z^^eJ+1?$uk9o=oziG-f{c5`XnnY=5ljfLsG8WFU5z$CaoI-i$bb7ge&oNyofE=7mrxWF3WS-Lo$DQ5H3oyr)|7B9$h19|z*%`vBr3CzSjM@e$JY%T_DOsSYzxGro_cl_Ae966<@s}}w?wlp;U5edm2o>Z-!?^=II8G{Ps;^V0kB0M^Gz5P4o`)OzQG+VF{-<XR}ho&&gcbJ#GSj8g(GLl72=q*WpT1n_rpbDlRZZ4VW6K`lMb+<WoT2l4eOw|O?>maS&`zj9Hs(=t6Y_cPSOjePaTXSE*3>TUDy?lep?i2-aV)va_us(rBQjQOJM+8YonCKmUHOPRH}8T2^mkjfeqtRWKoum6!*1()-<8l^8%YswMBl&Q7up6#hjJhqOJ<JHKs_ZIOOu8RwL3bI!t*YztRu#MHcdm%pEg-YJRl#wYLgf6{a*Ylfz@1+@+cGt5n;sZ*?ptuC2_{-B{s7ES6|NCD9ZF_1Ct<CWBdTc<N5ZA32rsb+7-v>6DO}6oqpOvN(!l?7ZeY_`xEiFsy8SB5vyqc4Rrwv`=ug=z$+Zh1VD|Btz7N!n!-6mUl;1Sp)h(3wCxuNPmd=?6AkHhcy?Y40JdSouwY=ZLl`XVP&SnnfMQBhD^s7lm0-j?AQzx7yFKW)H(WP|L|xZlGQ42j$Y}<zV`?*XV4m%rz_)?dz*XZ!VPX3nhgV&rBldqkStN-=#_b`2B&kOyCdoIY{=i_y4rz*2$9!_NgeJ_XXDAhm2Qo09_P7J!;_N03=z_OEdW`%3~jp+<>I(^@QtdWAar3Ld>HlzGMT#qU$bpOEFu#J8;hnl$b?&LU;-QBHxrA`Xz`1!v|BMTvO9n_i{kSTY3gkRs%AUCULg%@j^wk|gpM%3>3xs!<YX|>UVm;vEziVhxx%e+I>+-6a6><*Ob$Y|cklAXeff4=B!w5Lms45jiX#+t8pmnQi`uGd%X&R{I~)O@;uOSbBC4sZFdX58Ms11WTW1?lw{{y7?bY9E|1lnp%2zpZ4G6)lT_VG|t;)ilv}@p;9U}-MwAM`;qPI4NEz7kXaXPZD4GPe=H&;$#k-(~>{3B`Ql75Xs_Q|y2lykpE7pJE%yg{8rCg7Ggs4(lceo4W%6#<|0J}c^V^*!`7+vZ|t`|VEnN3<<9J}PI7N4c@EFpFClQZ$uaO4N7I?vlP2;OW=LH;ymD5jXJqQ<t>#u5c^GtVKJfQnq^_)nG*x@OJff3eSy2CWZ*R-E2Li$(0F1bVnN)riN)RU=b`67(S-VDU>?0=1snQQPY%%wKT<}+EbxTf2+LD7e8z5j7I6<b}F^}a;`rS_>K2S1g^1@kA{D#6LZr3^Gk{PwRPArk1Ouoa}G=PwduVr^Z*SeB+|%cX}<$Y?7Zj1C68a?=ejN^UF88T$jCP^ljXWFxE~E|);XQ*P)hJnX3ip_FIzaJStjn)Q<fg0%9h5J%b&yWcx2=I78=Q!yqoVd$CTaSNa##E2VNQ;NY!`11o#6Ru;dyAu5QCP&QYgh>1VxB@9p4>^iA)4=#mkKju^=)JJI(8C=gs@!+MT)8d_uwn_IAkBRHAEG646qtW{8(^3-vJm<7kPLU-TM`G5aiZ}fI>0_$g1rCP9)CSIGsUWEc(Y%L6{C%`xa05rfIW)HWf)=6}rY;Agn(|5TAQ<La)d40U3(+#*n!V_UHgu%3O`R)WRm^bePSP@-y9GD>2B?2kP#~|_G(9%B)r^6XbGzytsjD~-|fB|!S=Wv_SuT#g!tFC}uche0Wh+BKvBj-<~;w4Q&!FgFtcN6tUgzu||;$A*h`9xJ_CJ*d<DF^BP`b#-Z_vNdj=2+dAzcz;J9{v1ld&usKUt6Pgj}Bjcv-B#W%4nG~P9}r?c+{`IH&lznk~!S&MWNU<$if6J=4ELFUR%$fi^W(voVFZ9LP75`$pjq1lEI}nXBJ+hcYpr**KhT=J%kYXzAp!wxGRq*$u_JL$UI3Rrm8zgX}#_ZwDp&?&iO^bJJWoA*y$Y0=A44dACib2C$@{kmE;_`^2LW;UzBM3Bin=jq@9F0t89@C=H1-D&?Fx~=qhcVQT!(;-xh_+BMC(*T`Z&dm>E6@X<C)bRUQt|%b>@c30%Gu>SZKeQ0IuZ5w%s95CoA0k?Li9kR*owdXpr6{`LEcNVirNx(=0CXQlH4@IoJb75eBaZ~xbPv;NA6{JJ&x3%@qtt6GRwDBJm0PJBa8X^7`vS4kQyR$rNP+7o2{4Pf=C;6`06?aUmmP)6}bvrG6aLn}I)Al)tDXX|@3icbEf-es?oN31+gMdWmvN6yf;{IqIQqwi=G^l2rCTeJ2eDCe;y^FP=bB1qk)SuB@IkJ0LhK%dO}ZZDMdco?_y_rSZ9zvD2}rYwen7lstG!X-&&<G~_AbXI1o@q-lH-1LhO+TE3<GnVx3!#A1Q{UF0yYU)qta<@)Hk2+UZKK|QpTtE)y^^SShCUe;e>OrVALa8m&R^nrK_CPC50$s#NPvEvRc<Y)>6Jx0=cwoo7EnfAmEc-xD55ON?p$~Y`Cu{`W+&@7W^;9S7A@rU+cI2th<Y?HE?+tGFy#;cTsAI51-K=>-nLor$P7GPeQd4{+s1hDc-WKa%{uX_Nx*$+bu4JV&#SiAlE{22M$KVB25q%#*tj_xK?P>6gB<|bg-%J16*;Y1<h;i9&wd3<RJRoyLu8A-3d}p(m_+iyKkf+9>aEz^3vJfEDxd@7^vf;1I<4S9^r5g#EJza>jJ^k_;B{40@wrFeVLY%u|f1ugrfJC);Zc?H{at9gb3p<aGT}2y{X(@Nr<X!QKle;cpN~lT<03W3RLv*N`I8Fm51)=#-kV}YLld55WY?W_i^4KuWQ~LA@Wp0rTA1*XXLWy8h)5lR*S07j5%qY0?K(%mdDS{U)B2P%|+)@CA@+SGj`DlDf#@X8Rt%vnI@UbYR+xc}asmcRdE<{JEz-dcU=EGW=So4hw<+JGKfxh-)3`fT;`>bE~eJIyQ`w#HWU+NFfIe4(?4XeM{L70I1bkIkmv~($nij)!`DCTIe^x#{W>uBtf8~nY4&DtWDl@<<NzovJ#10&^R9hU?4ruZTY2jL9UI($OMZJRl+G)KhU>-x<J2;-|*&_q}z6*?!|&Ck44milm`zAiVh2)|zCd(x=6y0S&->gsPO*Y6FT7bs-e6O!pC?KE76g%%|s!8HtdaG}qEI7+7_&xHxLq(?#h^oGeQsDJQ_C57|<0~O6#=Wz(pR5<kfa_v1B9cwLK;WEtq-#TU&STRH*2y_RYkr*@g4u9^LW!R>5WG5M{l6m|EhOS7}vN(XGcZvS=;DKK*Cey4dC-QCkV2egqK+S)1UUs^3Q0Z!?4<%0*UJuESddh*)r8q1lYeQz0kC_Z0R?EOn`Gj^=3S1TF;Y=9ba@dpnuAt6#ZKJwU2zs|FTlyw+g&2h7mkWhs2_M7-Cxgi(8Hvo9N~V4gI?Ur&UpV`lgaM4!CB33bAGzZ9rig+mr#$i=>GMNuc8G7>ZSwMqI`crBf(Q-><1ImLYd!6D0~+N|7SZd*dCrZ>{oZ<=0Q)h0*E<=1ly4IBE@toe1qb>1z?Pc~2l>r#ayB?Q)?~z_H#*@+jNDgo=8rqdY@=qQF`b*7T!?d%C*L@rx6^`$urTPWa?*#K@^>u;s1-S=<%8Ey&aDG4b-Y9$k995;MYH%`+Uga0vq9iXo33$U>55mWj#>yqe91^w@9t7|7|MlP%#8pZP5Hoe&CC5?y4Tk`$z3FHU5t7kfE`M#A(H3QHZW9q=mtikL`s*xcp-hK`iY&&QlUPX5wtymz^cEry3;kd?Ct;F+5gSGy4v^l|GeJQEdi<K!vhbDK45{b-^}B3SB_rLmrK6=7g*LwEd')))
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
def audit():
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
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_ROW_SHADOW_BEGIN=INSTALLED; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d)],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_ROW_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_ROW_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_ROW_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    watched={n:sha(ROOT/n) for n in ('ident_az_reports.py','report_storage.py','completed_visit_totals.py','ident_az_v2.py','cash_payments.py','server.py','app.py')}
    need(watched['ident_az_reports.py']=='90cd3d2c5ff9e6d874def51302d32ec4b728beb492a321dd443dfe1bd42e069f','INSTALLED_SOURCE_CHANGED')
    audit()
    verify(watched);health()
    print('AZ_ROW_AUDIT=PASS; INSTALLED_CODE_UNCHANGED; NO_PRODUCTION_WRITES; NO_SERVICE_RESTART; SERVICE_ACTIVE',flush=True)
if __name__=='__main__':main()
